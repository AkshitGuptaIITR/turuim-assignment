"""Saved items and their chunks."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np

from app.config import EMBEDDING_DIMENSIONS, PREVIEW_LENGTH
from app.errors import DuplicateItem
from app.storage.database import Database, format_time, utc_now

ITEM_COLUMNS = f"""id, type, status, title, url, substr(content, 1, {PREVIEW_LENGTH}) AS preview,
    error_code, error_message, created_at, updated_at"""


@dataclass(frozen=True)
class Item:
    id: int
    type: str
    status: str
    title: str | None
    url: str | None
    preview: str | None
    error_code: str | None
    error_message: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ItemDetail(Item):
    """An item with its full text. Kept separate so that listing items doesn't load it all."""

    content: str | None


@dataclass(frozen=True)
class Chunk:
    """A chunk with the details of its item that a citation needs."""

    id: int
    text: str
    item_id: int
    item_type: str
    item_title: str | None
    item_url: str | None


class ItemStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    def create_or_retry(
        self, type: str, content_key: str, title: str | None = None, url: str | None = None, content: str | None = None
    ) -> Item:
        """Saves a new item as `processing`, or sets a `failed` one with the same content back to it (D9)."""
        with self._database.transaction() as connection:
            existing = connection.execute(
                "SELECT id, status FROM items WHERE content_key = ?", (content_key,)
            ).fetchone()
            if existing is None:
                now = format_time(utc_now())
                row = connection.execute(
                    f"""INSERT INTO items (type, status, title, url, content, content_key, created_at, updated_at)
                    VALUES (?, 'processing', ?, ?, ?, ?, ?, ?) RETURNING {ITEM_COLUMNS}""",
                    (type, title, url, content, content_key, now, now),
                ).fetchone()
                return Item(**row)
            if existing["status"] != "failed":
                raise DuplicateItem(existing["id"])
            return _set_status(connection, existing["id"], "processing")

    def get(self, item_id: int) -> ItemDetail | None:
        with self._database.connect() as connection:
            row = connection.execute(f"SELECT {ITEM_COLUMNS}, content FROM items WHERE id = ?", (item_id,)).fetchone()
        return ItemDetail(**row) if row else None

    def list_all(self) -> list[Item]:
        """Newest first."""
        with self._database.connect() as connection:
            rows = connection.execute(f"SELECT {ITEM_COLUMNS} FROM items ORDER BY id DESC").fetchall()
        return [Item(**row) for row in rows]

    def save_page(self, item_id: int, title: str | None, content: str, original_html: str) -> ItemDetail:
        """Saves what was fetched for a URL. Kept even if a later step fails."""
        with self._database.transaction() as connection:
            row = connection.execute(
                f"""UPDATE items SET title = ?, content = ?, original_html = ?
                WHERE id = ? RETURNING {ITEM_COLUMNS}, content""",
                (title, content, original_html, item_id),
            ).fetchone()
        return ItemDetail(**row)

    def mark_ready(self, item_id: int, chunks: list[str], embeddings: list[list[float]], embedding_model: str) -> Item:
        """Saves the chunks and the `ready` status together, so a failure leaves nothing searchable."""
        with self._database.transaction() as connection:
            connection.executemany(
                "INSERT INTO chunks (item_id, position, text, embedding, embedding_model) VALUES (?, ?, ?, ?, ?)",
                [
                    (item_id, position, text, np.asarray(embedding, dtype=np.float32).tobytes(), embedding_model)
                    for position, (text, embedding) in enumerate(zip(chunks, embeddings, strict=True))
                ],
            )
            return _set_status(connection, item_id, "ready")

    def mark_failed(self, item_id: int, error_code: str, error_message: str) -> Item:
        with self._database.transaction() as connection:
            return _set_status(connection, item_id, "failed", error_code, error_message)

    def fail_interrupted(self) -> None:
        """Marks every item still `processing` as `failed`. Only safe while nothing is being processed."""
        with self._database.transaction() as connection:
            for row in connection.execute("SELECT id FROM items WHERE status = 'processing'").fetchall():
                message = "The server restarted before this was finished. Please try again."
                _set_status(connection, row["id"], "failed", "interrupted", message)

    def embedding_models(self) -> set[str]:
        """Every model that saved chunks were embedded with."""
        with self._database.connect() as connection:
            rows = connection.execute("SELECT DISTINCT embedding_model FROM chunks").fetchall()
        return {row["embedding_model"] for row in rows}

    def load_embeddings(self) -> tuple[list[int], np.ndarray]:
        """Returns the chunk IDs of every `ready` item, and a matrix with one row per chunk."""
        with self._database.connect() as connection:
            rows = connection.execute(
                """SELECT chunks.id, chunks.embedding FROM chunks JOIN items ON items.id = chunks.item_id
                WHERE items.status = 'ready' ORDER BY chunks.id"""
            ).fetchall()
        vectors = np.frombuffer(b"".join(row["embedding"] for row in rows), dtype=np.float32)
        return [row["id"] for row in rows], vectors.reshape(len(rows), EMBEDDING_DIMENSIONS)

    def get_chunks(self, chunk_ids: list[int]) -> list[Chunk]:
        """Returns the chunks in the order of `chunk_ids`."""
        placeholders = ", ".join("?" * len(chunk_ids))
        with self._database.connect() as connection:
            rows = connection.execute(
                f"""SELECT chunks.id, chunks.text, items.id AS item_id, items.type AS item_type,
                    items.title AS item_title, items.url AS item_url
                FROM chunks JOIN items ON items.id = chunks.item_id WHERE chunks.id IN ({placeholders})""",
                chunk_ids,
            ).fetchall()
        chunks = {row["id"]: Chunk(**row) for row in rows}
        return [chunks[chunk_id] for chunk_id in chunk_ids]


def _set_status(
    connection: sqlite3.Connection,
    item_id: int,
    status: str,
    error_code: str | None = None,
    error_message: str | None = None,
) -> Item:
    """Every status change goes through here, so `updated_at` is always later than the previous value.
    The UI relies on that to pick the newest version of an item."""
    previous = connection.execute("SELECT updated_at FROM items WHERE id = ?", (item_id,)).fetchone()["updated_at"]
    earliest = datetime.fromisoformat(previous) + timedelta(milliseconds=1)
    updated_at = format_time(max(utc_now(), earliest))
    row = connection.execute(
        f"""UPDATE items SET status = ?, error_code = ?, error_message = ?, updated_at = ?
        WHERE id = ? RETURNING {ITEM_COLUMNS}""",
        (status, error_code, error_message, updated_at, item_id),
    ).fetchone()
    return Item(**row)
