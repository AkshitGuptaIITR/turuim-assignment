"""TestClient runs background work before returning, so an item is finished once ingest() returns."""

import asyncio
import io
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import MAX_CONCURRENT_INGESTIONS, MAX_NOTE_LENGTH, Settings
from app.main import create_app
from fakes import PER_DAY, FakeModels, api_error, rate_limit

NOTE = "Standup moved to 10am on Tuesdays."


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def ingest(client: TestClient, content: str = NOTE):
    return client.post("/ingest", json={"type": "note", "content": content})


def get_items(client: TestClient) -> list[dict]:
    return client.get("/items").json()["items"]


def test_saved_note_is_processing_then_ready(client: TestClient):
    response = ingest(client, f"  {NOTE}\nBring coffee. \n")
    assert response.status_code == 202
    saved = response.json()
    assert saved == {
        "id": 1,
        "type": "note",
        "status": "processing",
        "title": NOTE,
        "url": None,
        "preview": f"{NOTE}\nBring coffee.",
        "error": None,
        "created_at": saved["created_at"],
        "updated_at": saved["created_at"],
    }

    [item] = get_items(client)
    assert item["status"] == "ready"
    assert item["updated_at"] > saved["updated_at"]


def test_items_are_listed_newest_first_with_a_short_preview(client: TestClient):
    assert get_items(client) == []
    ingest(client, "first")
    ingest(client, "x" * 5_000)
    newest, oldest = get_items(client)
    assert oldest["title"] == "first"
    assert newest["preview"] == "x" * 200
    assert newest["title"] == "x" * 99 + "…"
    assert "content" not in newest


def test_one_item_includes_its_full_text(client: TestClient):
    item_id = ingest(client, "x" * 5_000).json()["id"]
    item = client.get(f"/items/{item_id}").json()
    assert item["content"] == "x" * 5_000
    assert "original_html" not in item


def test_unknown_item_returns_404(client: TestClient):
    response = client.get("/items/99")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "item_not_found"


@pytest.mark.parametrize("item_id", ["abc", "0", "9" * 30])
def test_invalid_item_id_returns_422(client: TestClient, item_id: str):
    response = client.get(f"/items/{item_id}")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_input"


@pytest.mark.parametrize(
    ("body", "field", "message"),
    [
        ({"type": "note", "content": " \n "}, "content", "Enter some text for the note."),
        ({"type": "note", "content": "x" * (MAX_NOTE_LENGTH + 1)}, "content", "up to 20,000 characters"),
        ({"type": "note"}, "content", "content"),
        ({"type": "note", "content": 5}, "content", "content"),
        ({"type": "note", "content": "\ud800"}, "content", "broken character"),
        ({"type": "pdf", "content": NOTE}, "type", "type"),
        ({"content": NOTE}, "type", "type"),
    ],
)
def test_invalid_note_is_rejected_and_not_saved(client: TestClient, body: dict, field: str, message: str):
    response = client.post("/ingest", content=json.dumps(body), headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert (error["code"], error["details"]) == ("invalid_input", {"field": field})
    assert message in error["message"]
    assert get_items(client) == []


def test_note_at_the_limit_is_accepted(client: TestClient):
    assert ingest(client, "x" * MAX_NOTE_LENGTH).status_code == 202


def test_duplicate_is_rejected(client: TestClient):
    item_id = ingest(client).json()["id"]
    response = ingest(client, f" {NOTE} ")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "duplicate_item"
    assert response.json()["error"]["details"] == {"item_id": item_id}
    assert len(get_items(client)) == 1


def test_failed_note_shows_its_reason_and_can_be_retried(client: TestClient, app: FastAPI, fake_gemini: FakeModels):
    fake_gemini.outcomes.append(rate_limit(PER_DAY))
    item_id = ingest(client).json()["id"]
    [failed] = get_items(client)
    assert failed["status"] == "failed"
    assert failed["error"]["code"] == "provider_rate_limited"
    assert "daily AI limit" in failed["error"]["message"]
    assert app.state.items.load_embeddings()[0] == []

    # As the UI does it: load the full text, then send it again.
    content = client.get(f"/items/{item_id}").json()["content"]
    retried = ingest(client, content)
    assert retried.status_code == 202
    assert retried.json()["id"] == item_id
    assert (retried.json()["status"], retried.json()["error"]) == ("processing", None)
    assert retried.json()["updated_at"] > failed["updated_at"]

    [item] = get_items(client)
    assert (item["status"], item["error"]) == ("ready", None)
    assert len(app.state.items.load_embeddings()[0]) == 1


def test_unexpected_failure_marks_the_item_failed_and_hides_the_cause(
    client: TestClient, fake_gemini: FakeModels, log_stream: io.StringIO
):
    fake_gemini.outcomes.append(TypeError("secret internal cause"))
    ingest(client)
    [item] = get_items(client)
    assert item["error"]["code"] == "internal_error"
    assert "secret" not in item["error"]["message"]
    assert "secret internal cause" in log_stream.getvalue()


def test_item_still_processing_is_failed_after_a_restart(app: FastAPI, settings: Settings, fake_gemini: FakeModels):
    interrupted = app.state.items.create_or_retry("note", "key", content="some text")
    restarted = TestClient(create_app(settings, fake_gemini.client))
    [item] = get_items(restarted)
    assert (item["status"], item["error"]["code"]) == ("failed", "interrupted")
    assert item["updated_at"] > interrupted.updated_at


def test_only_a_few_items_are_processed_at_once(app: FastAPI, fake_gemini: FakeModels, monkeypatch: pytest.MonkeyPatch):
    running = most_at_once = 0
    embed_content = fake_gemini.embed_content

    async def slow_embed_content(**call):
        nonlocal running, most_at_once
        running += 1
        most_at_once = max(most_at_once, running)
        await asyncio.sleep(0.02)
        running -= 1
        return await embed_content(**call)

    monkeypatch.setattr(fake_gemini, "embed_content", slow_embed_content)
    ids = [app.state.ingestion.save_note(f"note {number}").id for number in range(5)]

    async def process_all() -> None:
        await asyncio.gather(*(app.state.ingestion.process(item_id) for item_id in ids))

    asyncio.run(process_all())
    assert most_at_once == MAX_CONCURRENT_INGESTIONS
    assert all(item.status == "ready" for item in app.state.items.list_all())


def test_background_logs_can_be_traced(client: TestClient, fake_gemini: FakeModels, log_stream: io.StringIO):
    fake_gemini.outcomes.append(api_error(404))
    request_id = ingest(client).headers["X-Request-ID"]

    lines = [json.loads(line) for line in log_stream.getvalue().splitlines()]
    background = [line for line in lines if line["event"] in ("ai_call", "item_processed")]
    assert [(line["request_id"], line["item_id"]) for line in background] == [(request_id, 1), (request_id, 1)]
    summary = background[-1]
    assert (summary["status"], summary["failure_code"], summary["chunks"]) == ("failed", "provider_error", 1)
    assert "embedding_ms" in summary
    assert NOTE not in log_stream.getvalue()
