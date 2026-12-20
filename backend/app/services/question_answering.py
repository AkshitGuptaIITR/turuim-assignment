"""Answers a question from the saved content, or says that it can't."""

import asyncio
import logging

from app.config import MAX_RETRIEVED_CHUNKS, MIN_SCORE, QUESTION_LIMITS
from app.errors import AppError
from app.gemini import Gemini, TimeBudget
from app.logging_setup import record_duration
from app.rag.citations import check_citations
from app.rag.prompts import ANSWER_INSTRUCTIONS, GeneratedAnswer, build_answer_prompt
from app.rag.retrieval import Match, find_closest
from app.storage.items import ItemStore
from app.storage.messages import Message, MessageStore, Source

logger = logging.getLogger(__name__)

NOTHING_SAVED = "There's no saved content to search yet. Save a note or a web page first."
NOT_COVERED = "Your saved content doesn't answer this question."


class QuestionAnsweringService:
    def __init__(self, items: ItemStore, messages: MessageStore, gemini: Gemini) -> None:
        self._items = items
        self._messages = messages
        self._gemini = gemini

    async def answer(self, question: str) -> Message:
        """Saves and returns the result. If Gemini fails, raises its error and saves nothing."""
        # One line per question, with what's needed to see why it was or wasn't answered (D18).
        summary: dict = {"search_question": question, "outcome": "failed", "removed_citations": 0}
        try:
            text, sources = await self._answer(question, summary)
            return await asyncio.to_thread(
                self._messages.add, question, answered=bool(sources), answer=text, sources=sources
            )
        except AppError as error:
            summary["failure_code"] = error.code
            raise
        finally:
            level = logging.WARNING if summary["removed_citations"] else logging.INFO
            logger.log(level, "question_processed", extra=summary)

    async def _answer(self, question: str, summary: dict) -> tuple[str, list[Source]]:
        """An answer without sources means the question wasn't answered."""
        budget = TimeBudget(QUESTION_LIMITS)
        with record_duration(summary, "loading_ms"):
            chunk_ids, embeddings = await asyncio.to_thread(self._items.load_embeddings)
        if not chunk_ids:
            summary["outcome"] = "nothing_saved"
            return NOTHING_SAVED, []

        with record_duration(summary, "embedding_ms"):
            question_embedding = await self._gemini.embed_question(question, budget)
        with record_duration(summary, "search_ms"):
            closest = await asyncio.to_thread(
                find_closest, self._items, chunk_ids, embeddings, question_embedding, MAX_RETRIEVED_CHUNKS
            )
        # Includes the ones below the minimum score, to show how close they came.
        summary["closest_chunks"] = [{"id": match.chunk.id, "score": match.score} for match in closest]

        matches = [match for match in closest if match.score >= MIN_SCORE]
        summary["chunks_used"] = len(matches)
        if not matches:
            summary["outcome"] = "no_relevant_chunks"
            return NOT_COVERED, []

        prompt = build_answer_prompt(question, [match.chunk for match in matches])
        with record_duration(summary, "answer_ms"):
            generated = await self._gemini.generate("answer", ANSWER_INSTRUCTIONS, prompt, GeneratedAnswer, budget)
        if not generated.answered:
            summary["outcome"] = "declined_by_model"
            return NOT_COVERED, []

        checked = check_citations(generated.answer, len(matches))
        summary["removed_citations"] = checked.removed
        if not checked.cited:
            summary["outcome"] = "no_valid_citations"
            return NOT_COVERED, []

        summary["outcome"] = "answered"
        return checked.text, [_to_source(new, matches[old - 1]) for new, old in enumerate(checked.cited, 1)]


def _to_source(number: int, match: Match) -> Source:
    chunk = match.chunk
    return Source(
        number=number,
        item_id=chunk.item_id,
        type=chunk.item_type,
        title=chunk.item_title,
        url=chunk.item_url,
        snippet=chunk.text,
        score=match.score,
    )
