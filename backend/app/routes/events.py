"""GET /events, the live item updates."""

import asyncio
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app.schemas import ItemResponse
from app.storage.items import Item

router = APIRouter()


async def connect(request: Request) -> AsyncIterator[asyncio.Queue[Item]]:
    """Runs before the response starts. The browser reloads the list once the connection is open,
    so any change after that has to reach it as an update."""
    with request.app.state.broadcaster.connect() as updates:
        yield updates


@router.get("/events", response_class=EventSourceResponse)
async def stream_events(updates: Annotated[asyncio.Queue[Item], Depends(connect)]) -> AsyncIterator[ServerSentEvent]:
    """FastAPI also sends a comment every 15 seconds, which keeps the connection open."""
    # Some proxies, including Vite's, hold back the response until it has data, and the browser
    # can't tell that the connection is open until then.
    yield ServerSentEvent(comment="connected")
    while True:
        yield ServerSentEvent(event="item_updated", data=ItemResponse.from_item(await updates.get()))
