"""Request and response models (see API.md)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config import MAX_NOTE_LENGTH, MAX_QUESTION_LENGTH
from app.storage.items import Item, ItemDetail
from app.web.url_safety import clean_url


class NoteRequest(BaseModel):
    type: Literal["note"]
    content: str

    @field_validator("content")
    @classmethod
    def check_content(cls, content: str) -> str:
        return _check_text(content, MAX_NOTE_LENGTH, empty_message="Enter some text for the note.")


class UrlRequest(BaseModel):
    type: Literal["url"]
    url: str

    @field_validator("url")
    @classmethod
    def check_url(cls, url: str) -> str:
        return clean_url(url.strip())


IngestRequest = Annotated[NoteRequest | UrlRequest, Field(discriminator="type")]


class QuestionRequest(BaseModel):
    question: str

    @field_validator("question")
    @classmethod
    def check_question(cls, question: str) -> str:
        return _check_text(question, MAX_QUESTION_LENGTH, empty_message="Enter a question.")


def _check_text(text: str, max_length: int, empty_message: str) -> str:
    text = text.strip()
    if not text:
        raise ValueError(empty_message)
    if len(text) > max_length:
        raise ValueError(f"This can have up to {max_length:,} characters. Yours has {len(text):,}.")
    if any("\ud800" <= character <= "\udfff" for character in text):
        # Half of a character pair, which JSON allows but UTF-8 can't store.
        raise ValueError("This contains a broken character that can't be saved.")
    return text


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


class SourceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    number: int
    item_id: int
    type: str
    title: str | None
    url: str | None
    snippet: str
    score: float


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    question: str
    answered: bool
    answer: str
    sources: list[SourceResponse]
    created_at: str


class MessageListResponse(BaseModel):
    messages: list[MessageResponse]
