"""Our error types, and the single error format used by every endpoint (see API.md)."""

import math

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.logging_setup import request_id_var


INTERNAL_ERROR_MESSAGE = "Something went wrong on our side. Please try again."


class AppError(Exception):
    """A failure we expect. Its message is safe to show to the user."""

    status: int = 500
    """Only used if the error ends a request. In background work it's saved with the item instead."""
    code: str

    def __init__(self, message: str, details: dict | None = None, headers: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details
        self.headers = headers


class ItemNotFound(AppError):
    status = 404
    code = "item_not_found"

    def __init__(self) -> None:
        super().__init__("This item doesn't exist.")


class DuplicateItem(AppError):
    status = 409
    code = "duplicate_item"

    def __init__(self, item_id: int) -> None:
        super().__init__("You've already saved this.", {"item_id": item_id})


class BlockedUrl(AppError):
    code = "blocked_url"

    def __init__(self) -> None:
        super().__init__("This address leads to a private or internal network, so it can't be saved.")


class FetchTimeout(AppError):
    code = "fetch_timeout"

    def __init__(self) -> None:
        super().__init__("The page took too long to respond.")


class FetchFailed(AppError):
    code = "fetch_failed"


class UnsupportedContent(AppError):
    code = "unsupported_content"

    def __init__(self) -> None:
        super().__init__("Only web pages and plain text can be saved.")


class ContentTooLarge(AppError):
    code = "content_too_large"


class NoReadableText(AppError):
    code = "no_readable_text"

    def __init__(self) -> None:
        super().__init__("No readable text was found on this page. It may need JavaScript to show its content.")


class ProviderError(AppError):
    status = 502
    code = "provider_error"


class ProviderTimeout(AppError):
    status = 504
    code = "provider_timeout"


class ProviderRateLimited(AppError):
    status = 503
    code = "provider_rate_limited"

    def __init__(self, message: str, retry_after: float | None) -> None:
        seconds = math.ceil(retry_after) if retry_after else None
        headers = {"Retry-After": str(seconds)} if seconds else None
        super().__init__(message, {"retry_after_seconds": seconds}, headers)


def error_response(
    status: int,
    code: str,
    message: str,
    details: dict | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    error = {"code": code, "message": message, "details": details, "request_id": request_id_var.get()}
    return JSONResponse({"error": error}, status_code=status, headers=headers)


def internal_error_response() -> JSONResponse:
    return error_response(500, "internal_error", INTERNAL_ERROR_MESSAGE)


async def handle_app_error(request: Request, error: AppError) -> JSONResponse:
    return error_response(error.status, error.code, error.message, error.details, error.headers)


async def handle_validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
    problem = error.errors()[0]
    if problem["type"] == "json_invalid":
        return error_response(422, "invalid_input", "The request body isn't valid JSON.")

    if problem["type"] in ("union_tag_invalid", "union_tag_not_found"):
        return error_response(422, "invalid_input", "Check 'type': it must be 'note' or 'url'.", {"field": "type"})

    field = problem["loc"][-1]
    if field == "body":
        return error_response(422, "invalid_input", "The request body is missing or isn't a JSON object.")
    if problem["type"] == "value_error":  # Raised by our own checks in schemas.py.
        message = str(problem["ctx"]["error"])
    else:
        message = f"Check '{field}': {problem['msg']}."
    return error_response(422, "invalid_input", message, {"field": field})


async def handle_http_exception(request: Request, error: HTTPException) -> JSONResponse:
    """Covers errors raised by the framework itself, before any of our code runs."""
    if error.status_code == 404:
        return error_response(404, "not_found", "This address doesn't exist.")
    if error.status_code == 405:
        message = f"This address doesn't support {request.method} requests."
        return error_response(405, "method_not_allowed", message, headers=error.headers)
    if error.status_code == 400:
        return error_response(422, "invalid_input", "The request body couldn't be read.")
    return internal_error_response()


def register_error_handlers(app: FastAPI) -> None:
    # Unexpected failures are handled by RequestContextMiddleware.
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(HTTPException, handle_http_exception)
