import asyncio
import io
import json

import httpx2
import pytest
from google.genai.errors import ClientError

from app import gemini as gemini_module
from app.config import EMBEDDING_BATCH_SIZE, CallLimits, Settings
from app.errors import AppError, ProviderError, ProviderRateLimited, ProviderTimeout
from app.gemini import Gemini, TimeBudget
from fakes import PER_DAY, PER_MINUTE, Answer, FakeModels, answer, api_error, blocked_prompt, embeddings, rate_limit

KEY = "secret-test-key"
SECRET_TEXT = "the secret launch date is in March"


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Records the waits between attempts without waiting."""
    recorded: list[float] = []

    async def record(seconds: float) -> None:
        recorded.append(seconds)

    monkeypatch.setattr(gemini_module.asyncio, "sleep", record)
    monkeypatch.setattr(gemini_module.random, "uniform", lambda low, high: 0)
    return recorded


def make(outcomes: list) -> tuple[Gemini, FakeModels]:
    models = FakeModels(outcomes)
    return Gemini(Settings(_env_file=None, gemini_api_key=KEY), models.client), models


def budget(max_retries: int = 2, attempt_seconds: float = 15, total_seconds: float = 45) -> TimeBudget:
    return TimeBudget(CallLimits(max_retries, attempt_seconds, total_seconds))


def ask(gemini: Gemini, time_budget: TimeBudget | None = None) -> Answer:
    return asyncio.run(
        gemini.generate("answer", "Answer from the chunks.", SECRET_TEXT, Answer, time_budget or budget())
    )


def sent_texts(call: dict) -> list[str]:
    return [content.parts[0].text for content in call["contents"]]


def test_questions_and_documents_get_different_prefixes():
    gemini, models = make([])
    asyncio.run(gemini.embed_question("Where is it?", budget()))
    asyncio.run(gemini.embed_documents(["Some text"], "A title", budget()))
    asyncio.run(gemini.embed_documents(["Some text"], None, budget()))
    assert [sent_texts(call) for call in models.calls] == [
        ["task: question answering | query: Where is it?"],
        ["title: A title | text: Some text"],
        ["title: none | text: Some text"],
    ]


def test_generate_sends_the_instructions_and_schema():
    gemini, models = make([])
    ask(gemini)
    [call] = models.calls
    assert call["contents"] == SECRET_TEXT
    assert call["config"].system_instruction == "Answer from the chunks."
    assert call["config"].response_mime_type == "application/json"
    assert call["config"].response_schema is Answer


def test_unknown_embedding_model_names_its_own_setting():
    gemini, _ = make([api_error(404)])
    with pytest.raises(ProviderError, match="EMBEDDING_MODEL"):
        asyncio.run(gemini.embed_question("Where is it?", budget()))


def test_documents_are_sent_in_batches_with_one_content_each():
    gemini, models = make([])
    texts = [f"text {number}" for number in range(EMBEDDING_BATCH_SIZE + 1)]
    vectors = asyncio.run(gemini.embed_documents(texts, None, budget()))
    assert len(vectors) == len(texts)
    assert [len(call["contents"]) for call in models.calls] == [EMBEDDING_BATCH_SIZE, 1]


@pytest.mark.parametrize("response", [embeddings(1), embeddings(2, dimensions=3)])
def test_wrong_number_or_size_of_vectors_is_unusable(waits: list[float], response):
    gemini, models = make([response, response])
    with pytest.raises(ProviderError, match="unusable"):
        asyncio.run(gemini.embed_documents(["one", "two"], None, budget()))
    assert len(models.calls) == 2


@pytest.mark.parametrize(
    ("outcome", "error_type", "message", "attempts"),
    [
        (rate_limit(PER_MINUTE), ProviderRateLimited, "busy", 3),
        (rate_limit(PER_DAY, "20s"), ProviderRateLimited, "daily AI limit", 1),
        ("hang", ProviderTimeout, "too long", 3),
        (httpx2.ReadTimeout(""), ProviderTimeout, "too long", 3),
        (api_error(504), ProviderTimeout, "too long", 3),
        (api_error(503), ProviderError, "unavailable", 3),
        (httpx2.ConnectError(""), ProviderError, "unavailable", 3),
        (httpx2.DecodingError(""), ProviderError, "unavailable", 3),
        (json.JSONDecodeError("", "<html>", 0), ProviderError, "unusable", 2),
        (api_error(400, {"reason": "API_KEY_INVALID"}), ProviderError, "GEMINI_API_KEY", 1),
        (api_error(403), ProviderError, "GEMINI_API_KEY", 1),
        (api_error(404), ProviderError, "ANSWER_MODEL", 1),
        (api_error(400), ProviderError, "couldn't process", 1),
        (answer("MAX_TOKENS", parsed=None), ProviderError, "unusable", 2),
        (answer(parsed=None), ProviderError, "unusable", 2),
        (answer("SAFETY", parsed=None), ProviderError, "wouldn't process", 1),
        (blocked_prompt(), ProviderError, "wouldn't process", 1),
    ],
)
def test_failure_table(waits: list[float], outcome, error_type: type[AppError], message: str, attempts: int):
    gemini, models = make([outcome] * 5)
    with pytest.raises(error_type, match=message):
        ask(gemini, budget(attempt_seconds=0.01))
    assert len(models.calls) == attempts


def test_a_bug_in_our_code_is_not_retried_or_blamed_on_gemini(waits: list[float]):
    gemini, models = make([TypeError("our bug")])
    with pytest.raises(TypeError, match="our bug"):
        ask(gemini)
    assert len(models.calls) == 1


def test_temporary_failure_then_success(waits: list[float]):
    gemini, _ = make([api_error(503), api_error(503)])
    assert ask(gemini) == Answer(answer="42")
    assert waits == [1, 2]


def test_suggested_wait_is_used_and_reported(waits: list[float]):
    gemini, _ = make([rate_limit(PER_MINUTE, "7.2s")] * 3)
    with pytest.raises(ProviderRateLimited) as raised:
        ask(gemini)
    assert waits == [7.2, 7.2]
    assert raised.value.details == {"retry_after_seconds": 8}
    assert raised.value.headers == {"Retry-After": "8"}


def test_daily_limit_does_not_suggest_a_wait(waits: list[float]):
    gemini, _ = make([rate_limit(PER_DAY, "20s")])
    with pytest.raises(ProviderRateLimited) as raised:
        ask(gemini)
    assert raised.value.details == {"retry_after_seconds": None}
    assert raised.value.headers is None


@pytest.mark.parametrize(
    "details",
    [
        None,
        "text",
        [None],
        [{"violations": None}],
        [{"violations": [None]}],
        [{"violations": [{"quotaId": None}]}],
        [{"retryDelay": None}],
        [{"retryDelay": "soon"}],
    ],
)
def test_malformed_error_details_still_count_as_a_rate_limit(waits: list[float], details):
    error = ClientError(429, {"error": {"code": 429, "message": "busy", "status": "X", "details": details}})
    gemini, _ = make([error] * 3)
    with pytest.raises(ProviderRateLimited, match="in a minute"):
        ask(gemini)


def test_stops_at_once_if_the_wait_does_not_fit(waits: list[float]):
    gemini, models = make([rate_limit(PER_MINUTE, "50s")])
    with pytest.raises(ProviderRateLimited):
        ask(gemini)
    assert waits == []
    assert len(models.calls) == 1


def test_total_time_is_shared_between_calls():
    gemini, models = make(["hang"])
    shared = budget(max_retries=0, attempt_seconds=15, total_seconds=0.05)
    with pytest.raises(ProviderTimeout):
        asyncio.run(gemini.embed_question("first call", shared))
    with pytest.raises(ProviderTimeout):
        ask(gemini, shared)
    assert len(models.calls) == 1  # No time was left, so the second request was never sent.


def test_every_attempt_is_logged_without_the_key_or_the_text(waits: list[float], log_stream: io.StringIO):
    gemini, _ = make([rate_limit(PER_MINUTE, "2s")])
    ask(gemini)

    output = log_stream.getvalue()
    assert KEY not in output
    assert SECRET_TEXT not in output
    first, second = (json.loads(line) for line in output.splitlines())
    assert first["level"] == "warning"
    assert first["event"] == second["event"] == "ai_call"
    assert first["operation"] == "answer"
    assert (first["attempt"], first["outcome"], first["provider_status"]) == (1, "rate_limited", 429)
    assert first["retry_in_ms"] == 2000
    assert (second["level"], second["attempt"], second["outcome"]) == ("info", 2, "ok")
    assert (second["input_tokens"], second["output_tokens"], second["finish_reason"]) == (52, 182, "STOP")


def test_final_failure_is_logged_as_an_error(log_stream: io.StringIO):
    gemini, _ = make([api_error(404)])
    with pytest.raises(ProviderError):
        ask(gemini)
    entry = json.loads(log_stream.getvalue())
    assert (entry["level"], entry["outcome"], entry["retry_in_ms"]) == ("error", "unknown_model", None)


def test_trace_payloads_logs_prompts_and_responses_without_key(log_stream: io.StringIO):
    models = FakeModels([])
    gemini = Gemini(Settings(_env_file=None, gemini_api_key=KEY, log_trace_payloads=True), models.client)

    asyncio.run(gemini.embed_question("Where is it?", budget()))
    ask(gemini)

    output = log_stream.getvalue()
    assert KEY not in output
    entries = [json.loads(line) for line in output.splitlines()]
    by_event = [(entry["event"], entry.get("operation")) for entry in entries]
    assert ("ai_prompt", "embed_question") in by_event
    assert ("ai_response", "embed_question") in by_event
    assert ("ai_prompt", "answer") in by_event
    assert ("ai_response", "answer") in by_event

    answer_prompt = next(e for e in entries if e["event"] == "ai_prompt" and e["operation"] == "answer")
    assert answer_prompt["system_instruction"] == "Answer from the chunks."
    assert answer_prompt["prompt"] == SECRET_TEXT
    assert answer_prompt["schema"] == "Answer"

    answer_response = next(e for e in entries if e["event"] == "ai_response" and e["operation"] == "answer")
    assert answer_response["parsed"] == {"answer": "42"}
    assert answer_response["finish_reason"] == "STOP"
