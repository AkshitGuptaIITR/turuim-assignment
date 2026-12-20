"""Sends item updates to every open `GET /events` connection."""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager

from app.storage.items import Item


class EventBroadcaster:
    """Keeps the connections in memory, so it works with one server process (D6).
    Use it only from the event loop, because asyncio queues aren't safe to share between threads."""

    def __init__(self) -> None:
        self._connections: set[asyncio.Queue[Item]] = set()

    @contextmanager
    def connect(self) -> Iterator[asyncio.Queue[Item]]:
        """The queue receives every update published inside the block."""
        queue: asyncio.Queue[Item] = asyncio.Queue()
        self._connections.add(queue)
        try:
            yield queue
        finally:
            self._connections.remove(queue)

    def publish(self, item: Item) -> None:
        for queue in self._connections:
            queue.put_nowait(item)
