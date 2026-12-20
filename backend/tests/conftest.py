import io
import logging
from pathlib import Path

import pytest
from fastapi import FastAPI

from app.config import Settings
from app.logging_setup import JsonFormatter
from app.main import create_app
from fakes import FakeModels, FakePages


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, gemini_api_key="test-key", database_path=tmp_path / "test.db")


@pytest.fixture
def fake_gemini() -> FakeModels:
    return FakeModels([])


@pytest.fixture
def fake_pages() -> FakePages:
    return FakePages()


@pytest.fixture
def app(settings: Settings, fake_gemini: FakeModels, fake_pages: FakePages) -> FastAPI:
    return create_app(settings, fake_gemini.client, fake_pages)


@pytest.fixture
def log_stream(app: FastAPI) -> io.StringIO:
    """Receives the app's JSON log lines."""
    stream = io.StringIO()
    for handler in logging.getLogger().handlers:
        if isinstance(handler.formatter, JsonFormatter):
            handler.setStream(stream)
    return stream
