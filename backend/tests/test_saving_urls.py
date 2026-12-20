"""Saving URLs through the API, with fake pages. TestClient finishes the background work before returning."""

import io
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import MAX_TITLE_LENGTH
from app.errors import BlockedUrl, FetchTimeout
from app.web.page_fetcher import FetchedPage
from fakes import PER_DAY, FakeModels, FakePages, rate_limit

URL = "https://example.com/database"
ARTICLE = FetchedPage((Path(__file__).parent / "pages" / "article.html").read_bytes(), is_html=True, charset="utf-8")


@pytest.fixture
def client(app: FastAPI, fake_pages: FakePages) -> TestClient:
    fake_pages.by_url[URL] = ARTICLE
    return TestClient(app)


def save(client: TestClient, url: str = URL):
    return client.post("/ingest", json={"type": "url", "url": url})


def get_item(client: TestClient, item_id: int = 1) -> dict:
    return client.get(f"/items/{item_id}").json()


def test_saved_url_is_processing_then_ready(client: TestClient, app: FastAPI, fake_gemini: FakeModels):
    response = save(client)
    assert response.status_code == 202
    saved = response.json()
    assert (saved["type"], saved["status"], saved["url"]) == ("url", "processing", URL)
    assert (saved["title"], saved["preview"], saved["error"]) == (None, None, None)

    item = get_item(client)
    assert (item["status"], item["title"], item["url"]) == ("ready", "Choosing a database", URL)
    assert "single file" in item["content"]
    assert item["content"].startswith(item["preview"])
    assert len(app.state.items.load_embeddings()[0]) == 1
    assert "Choosing a database" in str(fake_gemini.calls[0]["contents"])


def test_original_html_is_stored_but_never_returned(client: TestClient, app: FastAPI):
    responses = [save(client), client.get("/items"), client.get("/items/1")]
    for response in responses:
        assert "original_html" not in response.text
        assert "tracking-script" not in response.text
    with app.state.items._database.connect() as connection:
        assert connection.execute("SELECT original_html FROM items").fetchone()[0] == ARTICLE.body.decode()


@pytest.mark.parametrize("url", [URL, "HTTPS://Example.com:443/database", f"  {URL}#setup  "])
def test_same_address_written_differently_is_a_duplicate(client: TestClient, url: str):
    save(client)
    response = save(client, url)
    assert response.status_code == 409
    assert response.json()["error"]["details"] == {"item_id": 1}


@pytest.mark.parametrize(
    ("body", "field", "message"),
    [
        ({"type": "url", "url": "example.com"}, "url", "starting with http:// or https://"),
        ({"type": "url", "url": ""}, "url", "starting with http:// or https://"),
        ({"type": "url", "url": "http://me:secret@example.com/"}, "url", "username or password"),
        ({"type": "url", "url": "https://example.com/\ud800"}, "url", "starting with http:// or https://"),
        ({"type": "url", "url": "https://example.com/" + "a" * 2048}, "url", "up to 2,048 characters"),
        ({"type": "url"}, "url", "url"),
        ({"type": "url", "content": "a note"}, "url", "url"),
    ],
)
def test_invalid_url_is_rejected_and_not_saved(client: TestClient, body: dict, field: str, message: str):
    response = client.post("/ingest", content=json.dumps(body), headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert (error["code"], error["details"]) == ("invalid_input", {"field": field})
    assert message in error["message"]
    assert client.get("/items").json() == {"items": []}


@pytest.mark.parametrize(
    ("page", "code"),
    [
        (BlockedUrl(), "blocked_url"),
        (FetchTimeout(), "fetch_timeout"),
        (FetchedPage(b"<html><body></body></html>", is_html=True, charset=None), "no_readable_text"),
        (FetchedPage(b"word " * 50_000, is_html=False, charset=None), "content_too_large"),
    ],
)
def test_page_that_cannot_be_used_fails_with_a_reason(
    client: TestClient, fake_pages: FakePages, fake_gemini: FakeModels, page: FetchedPage | Exception, code: str
):
    fake_pages.by_url[URL] = page
    save(client)
    item = get_item(client)
    assert (item["status"], item["error"]["code"], item["content"]) == ("failed", code, None)
    assert item["error"]["message"]
    assert fake_gemini.calls == []

    fake_pages.by_url[URL] = ARTICLE
    assert save(client).json()["id"] == item["id"]
    assert get_item(client)["status"] == "ready"


def test_page_is_kept_but_not_searchable_if_embedding_fails(client: TestClient, app: FastAPI, fake_gemini: FakeModels):
    fake_gemini.outcomes.append(rate_limit(PER_DAY))
    save(client)
    item = get_item(client)
    assert (item["status"], item["title"]) == ("failed", "Choosing a database")
    assert "single file" in item["content"]
    assert app.state.items.load_embeddings()[0] == []


def test_long_title_is_shortened(client: TestClient, fake_pages: FakePages):
    body = ARTICLE.body.replace(b"Choosing a database", b"Long title " * 50)
    fake_pages.by_url[URL] = FetchedPage(body, is_html=True, charset="utf-8")
    save(client)
    title = get_item(client)["title"]
    assert title.startswith("Long title") and len(title) <= MAX_TITLE_LENGTH


def test_log_shows_how_long_each_step_took(client: TestClient, log_stream: io.StringIO):
    save(client)
    lines = [json.loads(line) for line in log_stream.getvalue().splitlines()]
    [summary] = [line for line in lines if line["event"] == "item_processed"]
    assert {"fetching_ms", "extracting_ms", "embedding_ms", "saving_ms"} <= set(summary)
    assert "single file" not in log_stream.getvalue()
