"""POST /ingest, GET /items and GET /items/{id}."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Path, Request

from app.errors import ItemNotFound
from app.schemas import IngestRequest, ItemDetailResponse, ItemListResponse, ItemResponse, NoteRequest
from app.services.ingestion import IngestionService
from app.storage.items import ItemStore

MAX_ID = 2**63 - 1  # The largest integer SQLite can store.

router = APIRouter()


def get_ingestion(request: Request) -> IngestionService:
    return request.app.state.ingestion


def get_item_store(request: Request) -> ItemStore:
    return request.app.state.items


@router.post("/ingest", status_code=202)
def ingest(
    body: IngestRequest,
    background_tasks: BackgroundTasks,
    ingestion: Annotated[IngestionService, Depends(get_ingestion)],
) -> ItemResponse:
    item = ingestion.save_note(body.content) if isinstance(body, NoteRequest) else ingestion.save_url(body.url)
    background_tasks.add_task(ingestion.process, item.id)
    return ItemResponse.from_item(item)


@router.get("/items")
def list_items(items: Annotated[ItemStore, Depends(get_item_store)]) -> ItemListResponse:
    return ItemListResponse(items=[ItemResponse.from_item(item) for item in items.list_all()])


@router.get("/items/{item_id}")
def get_item(
    item_id: Annotated[int, Path(ge=1, le=MAX_ID)], items: Annotated[ItemStore, Depends(get_item_store)]
) -> ItemDetailResponse:
    item = items.get(item_id)
    if item is None:
        raise ItemNotFound
    return ItemDetailResponse.from_item(item)
