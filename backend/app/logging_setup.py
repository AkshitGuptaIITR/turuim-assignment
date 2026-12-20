"""Structured JSON logs that carry the current request's ID, and the item's ID in background work."""

import json
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
item_id_var: ContextVar[int | None] = ContextVar("item_id", default=None)

# Anything on a record beyond these was passed through `extra`. Uvicorn adds color_message.
STANDARD_ATTRIBUTES = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime", "color_message"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "event": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        if (item_id := item_id_var.get()) is not None:
            entry["item_id"] = item_id
        entry.update({key: value for key, value in vars(record).items() if key not in STANDARD_ATTRIBUTES})
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


@contextmanager
def record_duration(timings: dict[str, int], name: str) -> Iterator[None]:
    """Adds the time taken by the block to `timings`, in milliseconds, even if it fails."""
    started_at = time.perf_counter()
    try:
        yield
    finally:
        timings[name] = round((time.perf_counter() - started_at) * 1000)


def configure_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)

    # Send Uvicorn's own messages through the same format.
    for name in ("uvicorn", "uvicorn.error"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    # RequestContextMiddleware logs each request, with its ID and duration.
    logging.getLogger("uvicorn.access").disabled = True
    # gemini.py logs each Gemini call, so these lines would only repeat it.
    for name in ("httpx2", "google_genai"):
        logging.getLogger(name).setLevel(logging.WARNING)
    # These report every page they can't read. We save our own reason with the item.
    for name in ("trafilatura", "htmldate", "courlan"):
        logging.getLogger(name).setLevel(logging.CRITICAL)
