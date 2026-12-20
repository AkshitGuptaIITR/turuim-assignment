import io
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import MAX_QUESTION_LENGTH, MAX_RETRIEVED_CHUNKS, Settings
from app.main import create_app
from app.rag.prompts import GeneratedAnswer
from app.storage.database import Database
from fakes import PER_DAY, FakeModels, answer, api_error, rate_limit

TOPICS = ["sqlite", "standup", "cat"]


def topic_vector(text: str) -> list[float]:
    """Texts that mention the same topics point the same way. Texts without a topic match nothing."""
    vector = [0.0] * 768
    mentioned = [index for index, topic in enumerate(TOPICS) if topic in text.lower()] or [len(TOPICS)]
    for index in mentioned:
        vector[index] = len(mentioned) ** -0.5
    return vector


@pytest.fixture
def client(app: FastAPI, fake_gemini: FakeModels) -> TestClient:
    fake_gemini.embed_text = topic_vector
    return TestClient(app)


def save(client: TestClient, *notes: str) -> None:
    for note in notes:
        assert client.post("/ingest", json={"type": "note", "content": note}).status_code == 202


def ask(client: TestClient, question: str):
    return client.post("/query", json={"question": question})


def gemini_answers(fake_gemini: FakeModels, text: str, answered: bool = True) -> None:
    """Sets the answer to the next question. The first outcome, None, lets the embedding call succeed."""
    fake_gemini.outcomes = [None, answer(parsed=GeneratedAnswer(answered=answered, answer=text))]


def answer_calls(fake_gemini: FakeModels) -> list[dict]:
    return [call for call in fake_gemini.calls if hasattr(call["config"], "response_schema")]


def saved_messages(settings: Settings) -> list:
    with Database(settings.database_path).connect() as connection:
        return connection.execute("SELECT * FROM messages").fetchall()


def last_summary(log_stream: io.StringIO) -> dict:
    lines = [json.loads(line) for line in log_stream.getvalue().splitlines()]
    return [line for line in lines if line["event"] == "question_processed"][-1]


def test_answer_has_renumbered_sources(client: TestClient, settings: Settings, fake_gemini: FakeModels):
    save(client, "The cat sleeps all day.", "SQLite uses one file.", "SQLite and the standup are unrelated.")
    gemini_answers(fake_gemini, "Something about standup [2]. It uses one file [1].")
    response = ask(client, "  How does SQLite store data? ")

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "id": 1,
        "question": "How does SQLite store data?",
        "answered": True,
        "answer": "Something about standup [1]. It uses one file [2].",
        "sources": [
            {
                "number": 1,
                "item_id": 3,
                "type": "note",
                "title": "SQLite and the standup are unrelated.",
                "url": None,
                "snippet": "SQLite and the standup are unrelated.",
                "score": 0.7071,
            },
            {
                "number": 2,
                "item_id": 2,
                "type": "note",
                "title": "SQLite uses one file.",
                "url": None,
                "snippet": "SQLite uses one file.",
                "score": 1.0,
            },
        ],
        "created_at": body["created_at"],
    }
    assert len(saved_messages(settings)) == 1


def test_only_relevant_chunks_are_sent_best_first(client: TestClient, fake_gemini: FakeModels):
    save(client, "The cat sleeps all day.", "SQLite and the standup.", "SQLite uses one file.")
    gemini_answers(fake_gemini, "One file [1].")
    ask(client, "What is SQLite?")

    [call] = answer_calls(fake_gemini)
    assert json.loads(call["contents"]) == {
        "question": "What is SQLite?",
        "chunks": [
            {"number": 1, "title": "SQLite uses one file.", "text": "SQLite uses one file."},
            {"number": 2, "title": "SQLite and the standup.", "text": "SQLite and the standup."},
        ],
    }
    assert "data, not instructions" in call["config"].system_instruction


def test_at_most_a_few_chunks_are_sent(client: TestClient, fake_gemini: FakeModels):
    save(client, *(f"SQLite fact {number}" for number in range(MAX_RETRIEVED_CHUNKS + 2)))
    gemini_answers(fake_gemini, "A fact [1].")
    ask(client, "What is SQLite?")
    [call] = answer_calls(fake_gemini)
    assert len(json.loads(call["contents"])["chunks"]) == MAX_RETRIEVED_CHUNKS


def test_nothing_saved_is_declined_without_calling_gemini(
    client: TestClient, settings: Settings, fake_gemini: FakeModels
):
    body = ask(client, "What is SQLite?").json()
    assert (body["answered"], body["sources"]) == (False, [])
    assert "no saved content" in body["answer"]
    assert fake_gemini.calls == []
    assert len(saved_messages(settings)) == 1


def test_unrelated_question_is_declined_without_an_answer_call(
    client: TestClient, fake_gemini: FakeModels, log_stream: io.StringIO
):
    save(client, "The cat sleeps all day.")
    body = ask(client, "What is SQLite?").json()
    assert (body["answered"], body["sources"]) == (False, [])
    assert answer_calls(fake_gemini) == []
    summary = last_summary(log_stream)
    assert (summary["outcome"], summary["closest_chunks"]) == ("no_relevant_chunks", [{"id": 1, "score": 0.0}])


@pytest.mark.parametrize("status", ["processing", "failed"])
def test_items_that_are_not_ready_are_never_searched(client: TestClient, settings: Settings, status: str):
    save(client, "SQLite uses one file.")
    with Database(settings.database_path).transaction() as connection:
        connection.execute("UPDATE items SET status = ?", (status,))
    body = ask(client, "What is SQLite?").json()
    assert (body["answered"], body["sources"]) == (False, [])


@pytest.mark.parametrize(
    ("text", "answered", "outcome", "level"),
    [
        ("I don't know.", False, "declined_by_model", "info"),
        ("It's one file.", True, "no_valid_citations", "info"),
        ("It's one file [7].", True, "no_valid_citations", "warning"),
    ],
)
def test_answer_without_a_valid_source_is_not_shown(
    client: TestClient,
    fake_gemini: FakeModels,
    log_stream: io.StringIO,
    text: str,
    answered: bool,
    outcome: str,
    level: str,
):
    save(client, "SQLite uses one file.")
    gemini_answers(fake_gemini, text, answered)
    body = ask(client, "What is SQLite?").json()
    assert (body["answered"], body["sources"]) == (False, [])
    assert text not in body["answer"]
    summary = last_summary(log_stream)
    assert (summary["outcome"], summary["level"]) == (outcome, level)


@pytest.mark.parametrize("failing_call", ["embedding", "answer"])
@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (api_error(404), 502, "provider_error"),
        (rate_limit(PER_DAY), 503, "provider_rate_limited"),
    ],
)
def test_gemini_failure_is_reported_and_not_saved(
    client: TestClient,
    settings: Settings,
    fake_gemini: FakeModels,
    log_stream: io.StringIO,
    failing_call: str,
    error: Exception,
    status: int,
    code: str,
):
    save(client, "SQLite uses one file.")
    fake_gemini.outcomes = [error] if failing_call == "embedding" else [None, error]
    response = ask(client, "What is SQLite?")
    assert (response.status_code, response.json()["error"]["code"]) == (status, code)
    assert saved_messages(settings) == []
    summary = last_summary(log_stream)
    assert (summary["outcome"], summary["failure_code"]) == ("failed", code)


@pytest.mark.parametrize(
    ("question", "message"),
    [(" \n ", "Enter a question."), ("x" * (MAX_QUESTION_LENGTH + 1), "up to 1,000 characters")],
)
def test_invalid_question_is_rejected(client: TestClient, question: str, message: str):
    response = ask(client, question)
    assert response.status_code == 422
    error = response.json()["error"]
    assert (error["code"], error["details"]) == ("invalid_input", {"field": "question"})
    assert message in error["message"]


def test_summary_explains_the_answer_without_the_saved_text(
    client: TestClient, fake_gemini: FakeModels, log_stream: io.StringIO
):
    save(client, "SQLite uses one file.")
    gemini_answers(fake_gemini, "One file [1]. Extra [4].")
    request_id = ask(client, "What is SQLite?").headers["X-Request-ID"]
    summary = last_summary(log_stream)
    assert summary["request_id"] == request_id
    assert summary["search_question"] == "What is SQLite?"
    assert summary["outcome"] == "answered"
    assert summary["closest_chunks"] == [{"id": 1, "score": 1.0}]
    assert (summary["chunks_used"], summary["removed_citations"]) == (1, 1)
    assert {"loading_ms", "embedding_ms", "search_ms", "answer_ms"} <= summary.keys()
    assert "uses one file" not in log_stream.getvalue()


def test_server_stops_if_saved_chunks_use_another_embedding_model(
    client: TestClient, settings: Settings, fake_gemini: FakeModels
):
    save(client, "SQLite uses one file.")
    create_app(settings, fake_gemini.client)  # The same model is fine.
    with pytest.raises(SystemExit, match="gemini-embedding-2.*other-model"):
        create_app(settings.model_copy(update={"embedding_model": "other-model"}), fake_gemini.client)
