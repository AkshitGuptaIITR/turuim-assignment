"""Creates the app. Run with: uvicorn app.main:create_app --factory"""

from fastapi import FastAPI
from google import genai

from app.config import Settings, load_settings
from app.errors import register_error_handlers
from app.gemini import Gemini
from app.logging_setup import configure_logging
from app.middleware import RequestContextMiddleware
from app.routes import items
from app.services.ingestion import IngestionService
from app.storage.database import Database
from app.storage.items import ItemStore


def create_app(settings: Settings | None = None, gemini_client: genai.Client | None = None) -> FastAPI:
    """Tests pass their own settings and a fake Gemini client."""
    configure_logging()
    settings = settings or load_settings()

    item_store = ItemStore(Database(settings.database_path))
    # Background work doesn't survive a restart, so anything still processing was interrupted.
    item_store.fail_interrupted()

    app = FastAPI(title="AI Knowledge Inbox")
    app.state.items = item_store
    app.state.ingestion = IngestionService(item_store, Gemini(settings, gemini_client))
    app.include_router(items.router)
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)
    return app
