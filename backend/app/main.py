"""Creates the app. Run with: uvicorn app.main:create_app --factory --timeout-graceful-shutdown 3"""

import sys

from fastapi import FastAPI
from google import genai

from app.config import Settings, load_settings
from app.errors import register_error_handlers
from app.gemini import Gemini
from app.logging_setup import configure_logging
from app.middleware import RequestContextMiddleware
from app.routes import chat, events, items
from app.services.event_broadcaster import EventBroadcaster
from app.services.ingestion import IngestionService
from app.services.question_answering import QuestionAnsweringService
from app.storage.database import Database
from app.storage.items import ItemStore
from app.storage.messages import MessageStore
from app.web.page_fetcher import PageFetcher


def create_app(
    settings: Settings | None = None,
    gemini_client: genai.Client | None = None,
    page_fetcher: PageFetcher | None = None,
) -> FastAPI:
    """Tests pass their own settings, and fakes for Gemini and the internet."""
    configure_logging()
    settings = settings or load_settings()

    database = Database(settings.database_path)
    item_store = ItemStore(database)
    _check_embedding_model(item_store, settings)
    # Background work doesn't survive a restart, so anything still processing was interrupted.
    item_store.fail_interrupted()

    gemini = Gemini(settings, gemini_client)

    app = FastAPI(title="AI Knowledge Inbox")
    app.state.items = item_store
    app.state.broadcaster = EventBroadcaster()
    app.state.ingestion = IngestionService(
        item_store,
        gemini,
        page_fetcher or PageFetcher(),
        app.state.broadcaster,
        trace_payloads=settings.log_trace_payloads,
    )
    app.state.messages = MessageStore(database)
    app.state.question_answering = QuestionAnsweringService(
        item_store, app.state.messages, gemini, trace_payloads=settings.log_trace_payloads
    )
    app.include_router(items.router)
    app.include_router(chat.router)
    app.include_router(events.router)
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)
    return app


def _check_embedding_model(items: ItemStore, settings: Settings) -> None:
    """Vectors from different models can't be compared, so searching them together would give nonsense (D2)."""
    if other_models := items.embedding_models() - {settings.embedding_model}:
        sys.exit(
            f"Saved content was embedded with {', '.join(sorted(other_models))}, but EMBEDDING_MODEL is "
            f"{settings.embedding_model}. Change it back, or delete {settings.database_path} and save the content again."
        )
