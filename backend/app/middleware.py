"""Gives every request an ID, logs it, and turns unexpected failures into our error format."""

import logging
import time
import uuid

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.errors import internal_error_response
from app.logging_setup import request_id_var

logger = logging.getLogger(__name__)


class RequestContextMiddleware:
    """Plain ASGI, because FastAPI's handler for unexpected errors runs outside all middleware,
    so its responses would have no request ID."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid.uuid4().hex[:8]
        token = request_id_var.set(request_id)
        started_at = time.perf_counter()
        status: int | None = None

        async def send_with_request_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)
            # Logged here rather than after the app returns, which is only once background tasks finish.
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                duration_ms = round((time.perf_counter() - started_at) * 1000)
                fields = {"method": scope["method"], "path": scope["path"], "status": status}
                logger.info("request", extra={**fields, "duration_ms": duration_ms})

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            logger.exception("unexpected_error")
            if status is not None:
                raise  # The response has already started, so it can't be replaced.
            await internal_error_response()(scope, receive, send_with_request_id)
        finally:
            request_id_var.reset(token)
