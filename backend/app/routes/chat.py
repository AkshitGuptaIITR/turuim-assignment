"""POST /query, GET /messages and DELETE /messages."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.schemas import MessageListResponse, MessageResponse, QuestionRequest
from app.services.question_answering import QuestionAnsweringService
from app.storage.messages import MessageStore

router = APIRouter()


def get_question_answering(request: Request) -> QuestionAnsweringService:
    return request.app.state.question_answering


def get_message_store(request: Request) -> MessageStore:
    return request.app.state.messages


@router.post("/query")
async def query(
    body: QuestionRequest, service: Annotated[QuestionAnsweringService, Depends(get_question_answering)]
) -> MessageResponse:
    return MessageResponse.model_validate(await service.answer(body.question))


@router.get("/messages")
def list_messages(messages: Annotated[MessageStore, Depends(get_message_store)]) -> MessageListResponse:
    return MessageListResponse(messages=[MessageResponse.model_validate(message) for message in messages.list_all()])


@router.delete("/messages", status_code=204)
def clear_messages(messages: Annotated[MessageStore, Depends(get_message_store)]) -> None:
    messages.delete_all()
