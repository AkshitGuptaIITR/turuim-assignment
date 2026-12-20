import sqlite3
from pathlib import Path

import numpy as np
import pytest

from app.config import EMBEDDING_DIMENSIONS
from app.storage.database import Database
from app.storage.items import ItemStore

MODEL = "test-model"


@pytest.fixture
def database(tmp_path: Path) -> Database:
    return Database(tmp_path / "test.db")


@pytest.fixture
def store(database: Database) -> ItemStore:
    return ItemStore(database)


def vectors(count: int) -> list[list[float]]:
    return np.random.default_rng(0).random((count, EMBEDDING_DIMENSIONS)).tolist()


def count_chunks(database: Database) -> int:
    with database.connect() as connection:
        return connection.execute("SELECT count(*) FROM chunks").fetchone()[0]


def test_new_item_is_processing_and_survives_reopening(store: ItemStore, tmp_path: Path):
    item = store.create("note", "key", title="A title", content="Some text")
    assert (item.status, item.title, item.content) == ("processing", "A title", "Some text")
    assert item.created_at == item.updated_at
    assert ItemStore(Database(tmp_path / "test.db")).get(item.id) == item


def test_unknown_item(store: ItemStore):
    assert store.get(99) is None


def test_same_content_key_is_refused(store: ItemStore):
    store.create("note", "key")
    with pytest.raises(sqlite3.IntegrityError):
        store.create("note", "key")


def test_embeddings_and_text_are_unchanged_after_loading(store: ItemStore):
    item = store.create("url", "key", title="A title", url="https://example.com")
    embeddings = vectors(3)
    assert store.mark_ready(item.id, ["one", "two", "three"], embeddings, MODEL).status == "ready"

    chunk_ids, matrix = store.load_embeddings()
    assert matrix.dtype == np.float32
    assert np.array_equal(matrix, np.asarray(embeddings, dtype=np.float32))

    last, first = store.get_chunks([chunk_ids[2], chunk_ids[0]])
    assert (last.text, first.text) == ("three", "one")
    assert (first.item_id, first.item_type, first.item_title, first.item_url) == (
        item.id,
        "url",
        "A title",
        "https://example.com",
    )


def test_nothing_saved_gives_an_empty_matrix(store: ItemStore):
    chunk_ids, matrix = store.load_embeddings()
    assert chunk_ids == []
    assert matrix.shape == (0, EMBEDDING_DIMENSIONS)


def test_failure_midway_leaves_no_chunks(store: ItemStore, database: Database):
    item = store.create("note", "key")
    with pytest.raises(sqlite3.IntegrityError):
        store.mark_ready(item.id, ["saved first", None], vectors(2), MODEL)
    assert count_chunks(database) == 0
    assert store.get(item.id) == item


def test_chunks_without_an_embedding_are_refused(store: ItemStore, database: Database):
    item = store.create("note", "key")
    with pytest.raises(ValueError):
        store.mark_ready(item.id, ["one", "two"], vectors(1), MODEL)
    assert count_chunks(database) == 0


def test_only_ready_items_are_searchable(store: ItemStore, database: Database):
    item = store.create("note", "key")
    store.mark_ready(item.id, ["text"], vectors(1), MODEL)
    for status in ("processing", "failed"):
        with database.transaction() as connection:
            connection.execute("UPDATE items SET status = ?", (status,))
        assert store.load_embeddings()[0] == []


def test_updated_at_is_always_later(store: ItemStore, database: Database):
    item = store.create("note", "key")
    future = "2999-01-01T00:00:00.999Z"
    with database.transaction() as connection:
        connection.execute("UPDATE items SET updated_at = ?", (future,))
    assert store.mark_ready(item.id, [], [], MODEL).updated_at == "2999-01-01T00:00:01.000Z"
