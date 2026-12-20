"""POST /query."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.schemas import MessageResponse, QuestionRequest
from app.services.question_answering import QuestionAnsweringService

router = APIRouter()


def get_question_answering(request: Request) -> QuestionAnsweringService:
    return request.app.state.question_answering


@router.post("/query")
async def query(
    body: QuestionRequest, service: Annotated[QuestionAnsweringService, Depends(get_question_answering)]
) -> MessageResponse:
    return MessageResponse.model_validate(await service.answer(body.question))
