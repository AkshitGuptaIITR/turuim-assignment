"""GET /events never ends by itself, and TestClient waits for the end, so these tests call the app directly."""

import asyncio
import json
from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI

from app.services.ingestion import IngestionService
from fakes import PER_DAY, FakeModels, rate_limit


class Connection:
    def __init__(self) -> None:
        self.sent: asyncio.Queue[dict] = asyncio.Queue()

    async def start(self) -> dict[str, str]:
        message = await asyncio.wait_for(self.sent.get(), 1)
        assert (message["type"], message["status"]) == ("http.response.start", 200)
        # Sent at once, because a proxy may hold back the response until it has data.
        assert (await asyncio.wait_for(self.sent.get(), 1))["body"] == b": connected\n\n"
        return {name.decode().lower(): value.decode() for name, value in message["headers"]}

    async def next_update(self) -> dict:
        message = await asyncio.wait_for(self.sent.get(), 1)
        event, data, *end = message["body"].decode().split("\n")
        assert (event, end) == ("event: item_updated", ["", ""])
        return json.loads(data.removeprefix("data: "))


@asynccontextmanager
async def connect(app: FastAPI):
    """Opens a connection, and closes it like a browser tab at the end of the block."""
    connection = Connection()
    closed = asyncio.Event()
    request_read = False

    async def receive() -> dict:
        nonlocal request_read
        if not request_read:
            request_read = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await closed.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict) -> None:
        if closed.is_set():
            raise OSError("The connection is closed.")
        await connection.sent.put(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/events",
        "raw_path": b"/events",
        "query_string": b"",
        "root_path": "",
        "headers": [],
        "client": ("127.0.0.1", 1),
        "server": ("127.0.0.1", 8000),
    }
    task = asyncio.create_task(app(scope, receive, send))
    try:
        yield connection
    finally:
        closed.set()
        await asyncio.wait_for(task, 1)


@pytest.fixture
def ingestion(app: FastAPI) -> IngestionService:
    return app.state.ingestion


def test_every_connection_gets_each_status_change(app: FastAPI, ingestion: IngestionService):
    async def check() -> None:
        async with connect(app) as first, connect(app) as second:
            headers = await first.start()
            await second.start()
            assert headers["content-type"].startswith("text/event-stream")
            await ingestion.process(ingestion.save_note("Standup moved to 10am."))
            for connection in (first, second):
                processing, ready = await connection.next_update(), await connection.next_update()
                assert (processing["status"], ready["status"]) == ("processing", "ready")
                assert ready["updated_at"] > processing["updated_at"]
                assert ready["title"] == "Standup moved to 10am."
                assert "content" not in ready

    asyncio.run(check())


def test_failure_is_sent_with_its_reason(app: FastAPI, ingestion: IngestionService, fake_gemini: FakeModels):
    fake_gemini.outcomes.append(rate_limit(PER_DAY))

    async def check() -> None:
        async with connect(app) as connection:
            await connection.start()
            await ingestion.process(ingestion.save_note("A note"))
            await connection.next_update()
            failed = await connection.next_update()
            assert (failed["status"], failed["error"]["code"]) == ("failed", "provider_rate_limited")

    asyncio.run(check())


def test_change_right_after_opening_is_not_missed(app: FastAPI, ingestion: IngestionService):
    async def check() -> None:
        async with connect(app) as connection:
            while connection.sent.empty():
                await asyncio.sleep(0)
            # The response has only just started. The browser may already be reloading the list.
            app.state.broadcaster.publish(ingestion.save_note("A note"))
            await connection.start()
            assert (await connection.next_update())["preview"] == "A note"

    asyncio.run(check())


def test_closed_connection_is_forgotten(app: FastAPI, ingestion: IngestionService):
    async def check() -> None:
        async with connect(app) as staying:
            await staying.start()
            async with connect(app) as leaving:
                await leaving.start()
                assert len(app.state.broadcaster._connections) == 2
            assert len(app.state.broadcaster._connections) == 1
            await ingestion.process(ingestion.save_note("A note"))
            assert (await staying.next_update())["status"] == "processing"
            assert leaving.sent.empty()
        assert len(app.state.broadcaster._connections) == 0

    asyncio.run(check())
