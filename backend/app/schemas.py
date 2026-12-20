"""Request and response models (see API.md)."""

from typing import Literal

from pydantic import BaseModel, field_validator

from app.config import MAX_NOTE_LENGTH
from app.storage.items import Item, ItemDetail


class NoteRequest(BaseModel):
    type: Literal["note"]
    content: str

    @field_validator("content")
    @classmethod
    def check_content(cls, content: str) -> str:
        content = content.strip()
        if not content:
            raise ValueError("Enter some text for the note.")
        if len(content) > MAX_NOTE_LENGTH:
            raise ValueError(f"Notes can have up to {MAX_NOTE_LENGTH:,} characters. This one has {len(content):,}.")
        if any("\ud800" <= character <= "\udfff" for character in content):
            # Half of a character pair, which JSON allows but UTF-8 can't store.
            raise ValueError("This note contains a broken character that can't be saved.")
        return content


class ItemError(BaseModel):
    code: str
    message: str


class ItemResponse(BaseModel):
    id: int
    type: str
    status: str
    title: str | None
    url: str | None
    preview: str | None
    error: ItemError | None
    created_at: str
    updated_at: str

    @classmethod
    def from_item(cls, item: Item) -> "ItemResponse":
        return cls(**_item_fields(item))


class ItemDetailResponse(ItemResponse):
    content: str | None

    @classmethod
    def from_item(cls, item: ItemDetail) -> "ItemDetailResponse":
        return cls(**_item_fields(item), content=item.content)


class ItemListResponse(BaseModel):
    items: list[ItemResponse]


def _item_fields(item: Item) -> dict:
    return {
        "id": item.id,
        "type": item.type,
        "status": item.status,
        "title": item.title,
        "url": item.url,
        "preview": item.preview,
        "error": ItemError(code=item.error_code, message=item.error_message) if item.error_code else None,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }
