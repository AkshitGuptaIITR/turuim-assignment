"""Follow-up questions (D14): the history is used only to rewrite the question, never to answer it."""

import io
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.rag.prompts import ANSWER_INSTRUCTIONS, REWRITE_INSTRUCTIONS, GeneratedAnswer, RewrittenQuestion
from app.services.question_answering import NOTHING_SAVED
from fakes import FakeModels, answer, api_error
from test_query_api import ask, last_summary, save, saved_messages, topic_vector


@pytest.fixture
def client(app: FastAPI, fake_gemini: FakeModels) -> TestClient:
    fake_gemini.embed_text = topic_vector
    return TestClient(app)


def earlier_message(app: FastAPI, number: int) -> None:
    app.state.messages.add(f"Question {number}?", answered=True, answer=f"Answer {number} [1].", sources=[])


def gemini_rewrites(fake_gemini: FakeModels, rewritten: str, reply: str = "At 10am [1].") -> None:
    """The rewrite call comes first, then the question's embedding, then the answer."""
    fake_gemini.outcomes = [
        answer(parsed=RewrittenQuestion(question=rewritten)),
        None,
        answer(parsed=GeneratedAnswer(answered=True, answer=reply)),
    ]


def generate_calls(fake_gemini: FakeModels, instructions: str) -> list[dict]:
    return [
        call
        for call in fake_gemini.calls
        if getattr(call["config"], "system_instruction", None) == instructions
    ]


def searched_texts(fake_gemini: FakeModels) -> list[str]:
    return [call["contents"][0].parts[0].text for call in fake_gemini.calls if "query: " in str(call["contents"])]


def test_the_first_question_is_not_rewritten(client: TestClient, fake_gemini: FakeModels, log_stream: io.StringIO):
    save(client, "SQLite uses one file.")
    fake_gemini.outcomes = [None, answer(parsed=GeneratedAnswer(answered=True, answer="One file [1]."))]
    assert ask(client, "What is SQLite?").json()["answered"]
    assert generate_calls(fake_gemini, REWRITE_INSTRUCTIONS) == []
    assert last_summary(log_stream)["history_pairs"] == 0


def test_a_follow_up_is_searched_and_answered_with_only_the_rewritten_question(
    client: TestClient, fake_gemini: FakeModels, settings
):
    save(client, "SQLite uses one file.", "Standup is at 10am.")
    fake_gemini.outcomes = [None, answer(parsed=GeneratedAnswer(answered=True, answer="One file [1]."))]
    ask(client, "What is SQLite?")
    fake_gemini.calls.clear()

    gemini_rewrites(fake_gemini, "When is standup?")
    response = ask(client, "And when is that meeting?").json()

    [rewrite] = generate_calls(fake_gemini, REWRITE_INSTRUCTIONS)
    assert json.loads(rewrite["contents"]) == {
        "conversation": [{"question": "What is SQLite?", "answer": "One file [1]."}],
        "latest_question": "And when is that meeting?",
    }
    # The original question mentions no saved topic, so only the rewritten one can find the note.
    assert searched_texts(fake_gemini) == ["task: question answering | query: When is standup?"]
    [answering] = generate_calls(fake_gemini, ANSWER_INSTRUCTIONS)
    assert json.loads(answering["contents"])["question"] == "When is standup?"
    for earlier in ["What is SQLite?", "One file", "that meeting"]:
        assert earlier not in answering["contents"]

    assert response["answered"] and response["sources"][0]["snippet"] == "Standup is at 10am."
    assert response["question"] == "And when is that meeting?"
    assert saved_messages(settings)[-1]["question"] == "And when is that meeting?"


def test_only_the_last_three_pairs_are_sent(client: TestClient, app: FastAPI, fake_gemini: FakeModels):
    for number in range(1, 5):
        earlier_message(app, number)
    save(client, "Standup is at 10am.")
    gemini_rewrites(fake_gemini, "When is standup?")
    ask(client, "When is it?")
    [rewrite] = generate_calls(fake_gemini, REWRITE_INSTRUCTIONS)
    sent = json.loads(rewrite["contents"])["conversation"]
    assert [pair["question"] for pair in sent] == ["Question 2?", "Question 3?", "Question 4?"]


@pytest.mark.parametrize("failure", [api_error(400), answer(parsed=RewrittenQuestion(question="  "))])
def test_a_failed_rewrite_is_an_error_not_a_poor_answer(
    client: TestClient, app: FastAPI, fake_gemini: FakeModels, settings, failure
):
    earlier_message(app, 1)
    save(client, "Standup is at 10am.")
    fake_gemini.calls.clear()
    fake_gemini.outcomes = [failure]
    response = ask(client, "When is it?")
    assert (response.status_code, response.json()["error"]["code"]) == (502, "provider_error")
    assert len(fake_gemini.calls) == 1  # No search and no answer.
    assert len(saved_messages(settings)) == 1


def test_after_clearing_the_chat_the_next_question_is_not_rewritten(
    client: TestClient, app: FastAPI, fake_gemini: FakeModels
):
    earlier_message(app, 1)
    save(client, "Standup is at 10am.")
    client.delete("/messages")
    fake_gemini.outcomes = [None, answer(parsed=GeneratedAnswer(answered=True, answer="At 10am [1]."))]
    assert ask(client, "When is standup?").json()["answered"]
    assert generate_calls(fake_gemini, REWRITE_INSTRUCTIONS) == []


def test_with_nothing_saved_a_follow_up_calls_no_gemini(client: TestClient, app: FastAPI, fake_gemini: FakeModels):
    earlier_message(app, 1)
    assert ask(client, "And then?").json()["answer"] == NOTHING_SAVED
    assert fake_gemini.calls == []


def test_summary_has_the_rewritten_question_and_its_time(
    client: TestClient, app: FastAPI, fake_gemini: FakeModels, log_stream: io.StringIO
):
    earlier_message(app, 1)
    save(client, "Standup is at 10am.")
    gemini_rewrites(fake_gemini, "When is standup?")
    ask(client, "When is it?")
    summary = last_summary(log_stream)
    assert (summary["search_question"], summary["history_pairs"]) == ("When is standup?", 1)
    assert "rewrite_ms" in summary
    assert "Answer 1" not in log_stream.getvalue()
