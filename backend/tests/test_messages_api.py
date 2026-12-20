import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.rag.prompts import GeneratedAnswer, RewrittenQuestion
from fakes import FakeModels, answer


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def ask(client: TestClient, fake_gemini: FakeModels, question: str, text: str = "One file [1].", follow_up=False) -> dict:
    rewrite = [answer(parsed=RewrittenQuestion(question=question))] if follow_up else []
    fake_gemini.outcomes = [*rewrite, None, answer(parsed=GeneratedAnswer(answered=True, answer=text))]
    return client.post("/query", json={"question": question}).json()


def get_messages(client: TestClient) -> list[dict]:
    response = client.get("/messages")
    assert response.status_code == 200
    return response.json()["messages"]


def test_history_is_empty_at_first(client: TestClient):
    assert get_messages(client) == []


def test_history_keeps_its_order_and_sources_after_a_restart(
    client: TestClient, settings: Settings, fake_gemini: FakeModels
):
    client.post("/ingest", json={"type": "note", "content": "SQLite uses one file. Zoë said so."})
    first = ask(client, fake_gemini, "What is SQLite?")
    second = ask(client, fake_gemini, "Who said so?", "No source.", follow_up=True)
    assert (len(first["sources"]), second["answered"]) == (1, False)

    fake_gemini.calls.clear()
    restarted = TestClient(create_app(settings, fake_gemini.client))
    assert get_messages(restarted) == [first, second]
    assert fake_gemini.calls == []  # The history stays available when Gemini isn't.


def test_clearing_the_chat_keeps_saved_items(client: TestClient, fake_gemini: FakeModels):
    client.post("/ingest", json={"type": "note", "content": "SQLite uses one file."})
    cleared = ask(client, fake_gemini, "What is SQLite?")

    response = client.delete("/messages")
    assert (response.status_code, response.content) == (204, b"")
    assert get_messages(client) == []
    assert [item["status"] for item in client.get("/items").json()["items"]] == ["ready"]

    # Another tab may still show the old message, so its ID isn't used again.
    asked_later = ask(client, fake_gemini, "What is SQLite?")
    assert asked_later["id"] > cleared["id"]
    assert get_messages(client) == [asked_later]


def test_clearing_an_empty_chat_is_fine(client: TestClient):
    assert client.delete("/messages").status_code == 204
