"""Creates the app. Run with: uvicorn app.main:create_app --factory"""

from fastapi import FastAPI

from app.config import Settings, load_settings
from app.errors import register_error_handlers
from app.logging_setup import configure_logging
from app.middleware import RequestContextMiddleware


def create_app(settings: Settings | None = None) -> FastAPI:
    configure_logging()

    app = FastAPI(title="AI Knowledge Inbox")
    app.state.settings = settings or load_settings()
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)
    return app
