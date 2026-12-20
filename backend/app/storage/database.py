"""SQLite connections, table creation and the stored time format."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY,
    type TEXT NOT NULL CHECK (type IN ('note', 'url')),
    status TEXT NOT NULL CHECK (status IN ('processing', 'ready', 'failed')),
    title TEXT,
    url TEXT,
    content TEXT,
    original_html TEXT,
    content_key TEXT NOT NULL UNIQUE,
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL REFERENCES items (id),
    position INTEGER NOT NULL,
    text TEXT NOT NULL,
    embedding BLOB NOT NULL,
    embedding_model TEXT NOT NULL,
    UNIQUE (item_id, position)
);

-- AUTOINCREMENT, because a tab can still show cleared messages, so their IDs must not be used again.
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question TEXT NOT NULL,
    answered INTEGER NOT NULL CHECK (answered IN (0, 1)),
    answer TEXT NOT NULL,
    sources TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def format_time(time: datetime) -> str:
    """The format in API.md. Every value has the same length, so they also sort as text."""
    return time.isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Database:
    """Opens a new connection for each use, because SQLite connections can't be shared between threads."""

    def __init__(self, path: Path) -> None:
        self._path = path
        with self.connect() as connection:
            connection.executescript(SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """For reading. Use transaction() to write."""
        connection = sqlite3.connect(self._path, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Saves everything written inside the block, or nothing if it raises."""
        with self.connect() as connection:
            # IMMEDIATE takes the write lock now, so nothing read here can change before we write.
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
            except BaseException:
                connection.execute("ROLLBACK")
                raise
            connection.execute("COMMIT")
