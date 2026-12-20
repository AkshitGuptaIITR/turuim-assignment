import io
import logging

import pytest
from fastapi import FastAPI

from app.config import Settings
from app.logging_setup import JsonFormatter
from app.main import create_app


@pytest.fixture
def app() -> FastAPI:
    return create_app(Settings(_env_file=None, gemini_api_key="test-key"))


@pytest.fixture
def log_stream(app: FastAPI) -> io.StringIO:
    """Receives the app's JSON log lines."""
    stream = io.StringIO()
    for handler in logging.getLogger().handlers:
        if isinstance(handler.formatter, JsonFormatter):
            handler.setStream(stream)
    return stream
