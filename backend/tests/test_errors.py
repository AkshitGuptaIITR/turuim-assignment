import io
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.errors import ProviderRateLimited


class Body(BaseModel):
    question: str


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    """Adds routes for the failures that no real endpoint can produce on demand."""

    @app.post("/test/validate")
    def validate(body: Body) -> None: ...

    @app.get("/test/crash")
    def crash() -> None:
        raise RuntimeError("secret internal cause")

    @app.get("/test/rate-limited")
    def rate_limited(wait: float | None = None) -> None:
        raise ProviderRateLimited("The AI service is busy.", wait)

    return TestClient(app)


def assert_error(response, status: int, code: str) -> dict:
    assert response.status_code == status
    assert response.json().keys() == {"error"}
    error = response.json()["error"]
    assert error.keys() == {"code", "message", "details", "request_id"}
    assert error["code"] == code
    assert error["message"]
    assert error["request_id"] == response.headers["X-Request-ID"]
    return error


def test_invalid_field_is_named(client: TestClient):
    error = assert_error(client.post("/test/validate", json={}), 422, "invalid_input")
    assert error["details"] == {"field": "question"}


@pytest.mark.parametrize("body", [b"", b"{not json", b"[]", b'"text"', b"\xff\xfe\xfa"])
def test_unreadable_body(client: TestClient, body: bytes):
    response = client.post("/test/validate", content=body, headers={"Content-Type": "application/json"})
    assert_error(response, 422, "invalid_input")


def test_unknown_route(client: TestClient):
    assert_error(client.get("/nowhere"), 404, "not_found")


def test_wrong_method(client: TestClient):
    response = client.get("/test/validate")
    assert_error(response, 405, "method_not_allowed")
    assert response.headers["Allow"] == "POST"


def test_rate_limit_says_when_to_try_again(client: TestClient):
    response = client.get("/test/rate-limited?wait=7.2")
    error = assert_error(response, 503, "provider_rate_limited")
    assert error["details"] == {"retry_after_seconds": 8}
    assert response.headers["Retry-After"] == "8"


def test_rate_limit_with_unknown_wait_has_no_header(client: TestClient):
    response = client.get("/test/rate-limited")
    error = assert_error(response, 503, "provider_rate_limited")
    assert error["details"] == {"retry_after_seconds": None}
    assert "Retry-After" not in response.headers


def test_unexpected_failure_hides_the_cause_but_logs_it(client: TestClient, log_stream: io.StringIO):
    response = client.get("/test/crash")
    error = assert_error(response, 500, "internal_error")
    assert "secret" not in response.text

    lines = [json.loads(line) for line in log_stream.getvalue().splitlines()]
    logged = {line["event"]: line for line in lines if line["request_id"] == error["request_id"]}
    assert "secret internal cause" in logged["unexpected_error"]["exception"]
    assert logged["request"]["status"] == 500
    assert logged["request"]["path"] == "/test/crash"
