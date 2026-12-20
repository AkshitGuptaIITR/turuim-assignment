"""The single error format used by every endpoint (see API.md)."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.logging_setup import request_id_var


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
    return error_response(500, "internal_error", "Something went wrong on our side. Please try again.")


async def handle_validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
    problem = error.errors()[0]
    if problem["type"] == "json_invalid":
        return error_response(422, "invalid_input", "The request body isn't valid JSON.")

    field = problem["loc"][-1]
    if field == "body":
        return error_response(422, "invalid_input", "The request body is missing or isn't a JSON object.")
    return error_response(422, "invalid_input", f"Check '{field}': {problem['msg']}.", {"field": field})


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
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(HTTPException, handle_http_exception)
