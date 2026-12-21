"""End-to-end checks for opt-in payload trace logging (`LOG_TRACE_PAYLOADS=true`)."""

import io
import json
import logging
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import MIN_SCORE, Settings
from app.logging_setup import JsonFormatter
from app.main import create_app
from app.rag.prompts import GeneratedAnswer, RewrittenQuestion
from app.web.page_fetcher import FetchedPage
from fakes import FakeModels, FakePages, answer

URL = "https://example.com/database"
ARTICLE = FetchedPage((Path(__file__).parent / "pages" / "article.html").read_bytes(), is_html=True, charset="utf-8")


def _topic_vector(text: str) -> list[float]:
    topics = ["sqlite", "cat"]
    vector = [0.0] * 768
    mentioned = [index for index, topic in enumerate(topics) if topic in text.lower()] or [len(topics)]
    for index in mentioned:
        vector[index] = len(mentioned) ** -0.5
    return vector


def _trace_app(tmp_path: Path, fake_gemini: FakeModels, fake_pages: FakePages) -> tuple[TestClient, io.StringIO]:
    settings = Settings(
        _env_file=None,
        gemini_api_key="super-secret-key",
        database_path=tmp_path / "trace.db",
        log_trace_payloads=True,
    )
    app = create_app(settings, fake_gemini.client, fake_pages)
    stream = io.StringIO()
    for handler in logging.getLogger().handlers:
        if isinstance(handler.formatter, JsonFormatter):
            handler.setStream(stream)
    return TestClient(app), stream


def test_trace_logging_captures_ingestion_memory_retrieval_and_prompts(tmp_path: Path):
    fake_gemini = FakeModels([])
    fake_gemini.embed_text = _topic_vector
    fake_pages = FakePages()
    fake_pages.by_url[URL] = ARTICLE
    client, stream = _trace_app(tmp_path, fake_gemini, fake_pages)

    # 1. Ingest a URL and a note (one relevant, one below MIN_SCORE for the question).
    ingest_res = client.post("/ingest", json={"type": "url", "url": URL})
    assert ingest_res.status_code == 202
    ingest_req_id = ingest_res.headers["X-Request-ID"]
    assert client.post("/ingest", json={"type": "note", "content": "The cat sleeps all day."}).status_code == 202

    # 2. Ask first question, then a follow-up to exercise chat memory + rewrite + retrieval + citations.
    fake_gemini.outcomes = [None, answer(parsed=GeneratedAnswer(answered=True, answer="It uses a single file [1]."))]
    assert client.post("/query", json={"question": "How does SQLite work?"}).status_code == 200

    stream.truncate(0)
    stream.seek(0)

    fake_gemini.outcomes = [
        answer(parsed=RewrittenQuestion(question="Does SQLite store data in one file?")),
        None,
        answer(parsed=GeneratedAnswer(answered=True, answer="Yes, SQLite uses one file [1]. Ignore [9].")),
    ]
    query_res = client.post("/query", json={"question": "Does it use one file?"})
    assert query_res.status_code == 200
    query_req_id = query_res.headers["X-Request-ID"]

    # Check both the earlier ingestion trace (re-read isn't needed if we keep ingestion separate, so test URL trace too).
    entries = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert "super-secret-key" not in stream.getvalue()

    by_event = {entry["event"]: entry for entry in entries}
    assert by_event["chat_memory"]["request_id"] == query_req_id
    assert by_event["chat_memory"]["history_pairs"] == 1
    assert by_event["chat_memory"]["chat_history"][0]["question"] == "How does SQLite work?"
    assert by_event["chat_memory"]["chat_history"][0]["answer"] == "It uses a single file [1]."

    retrieval = by_event["vector_retrieval"]
    assert retrieval["total_chunks_searched"] == 2
    assert retrieval["min_score"] == MIN_SCORE
    assert len(retrieval["retrieved_chunks"]) == 2
    passed = [chunk for chunk in retrieval["retrieved_chunks"] if chunk["passed_min_score"]]
    dropped = [chunk for chunk in retrieval["retrieved_chunks"] if not chunk["passed_min_score"]]
    assert len(passed) == 1 and passed[0]["item_title"] == "Choosing a database"
    assert "single file" in passed[0]["text"]
    assert len(dropped) == 1 and "cat sleeps" in dropped[0]["text"]

    prompts = [entry for entry in entries if entry["event"] == "ai_prompt"]
    assert [entry["operation"] for entry in prompts] == ["rewrite", "embed_question", "answer"]
    assert "How does SQLite work?" in prompts[0]["prompt"]
    assert "single file" in prompts[2]["prompt"]

    responses = [entry for entry in entries if entry["event"] == "ai_response"]
    assert [entry["operation"] for entry in responses] == ["rewrite", "embed_question", "answer"]
    assert responses[0]["parsed"] == {"question": "Does SQLite store data in one file?"}
    assert responses[2]["parsed"] == {"answered": True, "answer": "Yes, SQLite uses one file [1]. Ignore [9]."}

    checked = by_event["answer_checked"]
    assert checked["raw_answer"] == "Yes, SQLite uses one file [1]. Ignore [9]."
    assert checked["checked_answer"] == "Yes, SQLite uses one file [1]. Ignore."
    assert checked["cited_chunk_numbers"] == [1]
    assert checked["removed_citations"] == 1
    assert ingest_req_id != query_req_id


def test_trace_logging_captures_url_ingestion_payloads(tmp_path: Path):
    fake_gemini = FakeModels([])
    fake_pages = FakePages()
    fake_pages.by_url[URL] = ARTICLE
    client, stream = _trace_app(tmp_path, fake_gemini, fake_pages)

    response = client.post("/ingest", json={"type": "url", "url": URL})
    assert response.status_code == 202
    request_id = response.headers["X-Request-ID"]

    entries = [json.loads(line) for line in stream.getvalue().splitlines()]
    by_event = {entry["event"]: entry for entry in entries}

    assert by_event["page_fetched"]["request_id"] == request_id
    assert by_event["page_fetched"]["item_id"] == 1
    assert by_event["page_fetched"]["url"] == URL
    assert by_event["page_fetched"]["is_html"] is True

    assert by_event["page_extracted"]["title"] == "Choosing a database"
    assert "single file" in by_event["page_extracted"]["extracted_text"]

    assert by_event["ingestion_chunks"]["chunk_count"] == 1
    assert "single file" in by_event["ingestion_chunks"]["chunks"][0]["text"]

    embed_prompt = next(e for e in entries if e["event"] == "ai_prompt" and e["operation"] == "embed_document")
    assert embed_prompt["item_id"] == 1
    assert embed_prompt["texts"][0].startswith("title: Choosing a database | text: ")
