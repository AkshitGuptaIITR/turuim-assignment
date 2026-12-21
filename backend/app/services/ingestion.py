"""Saves new content, and processes it in the background until it's `ready` or `failed` (D6)."""

import asyncio
import hashlib
import logging

from app.config import (
    CHUNK_OVERLAP_TOKENS,
    CHUNK_TOKENS,
    INGESTION_LIMITS,
    MAX_CONCURRENT_INGESTIONS,
    MAX_TITLE_LENGTH,
)
from app.errors import INTERNAL_ERROR_MESSAGE, AppError
from app.gemini import Gemini, TimeBudget
from app.logging_setup import item_id_var, record_duration
from app.rag.chunking import split_text
from app.services.event_broadcaster import EventBroadcaster
from app.storage.items import Item, ItemDetail, ItemStore
from app.web.page_fetcher import PageFetcher
from app.web.text_extraction import extract_page

logger = logging.getLogger(__name__)


class IngestionService:
    def __init__(
        self,
        items: ItemStore,
        gemini: Gemini,
        page_fetcher: PageFetcher,
        broadcaster: EventBroadcaster,
        trace_payloads: bool = False,
    ) -> None:
        self._items = items
        self._gemini = gemini
        self._page_fetcher = page_fetcher
        self._broadcaster = broadcaster
        self._trace_payloads = trace_payloads
        self._slots = asyncio.Semaphore(MAX_CONCURRENT_INGESTIONS)

    def save_note(self, content: str) -> Item:
        """Saves a note as `processing`. The caller must then run process()."""
        content_key = "note:" + hashlib.sha256(content.encode()).hexdigest()
        title = _shorten_title(content.splitlines()[0])
        return self._items.create_or_retry("note", content_key, title=title, content=content)

    def save_url(self, url: str) -> Item:
        """Like save_note(). Expects a URL from clean_url(), so that the same address is never saved twice."""
        return self._items.create_or_retry("url", "url:" + url, url=url)

    async def process(self, saved: Item) -> None:
        """Never raises for a failed item. The failure is saved with the item instead."""
        item_id_var.set(saved.id)
        self._broadcaster.publish(saved)  # Other open tabs don't know about it yet.
        async with self._slots:
            timings: dict[str, int] = {}
            chunks: list[str] = []
            failure: tuple[str, str] | None = None
            try:
                item = await asyncio.to_thread(self._items.get, saved.id)
                if item.type == "url":
                    item = await self._load_page(item, timings)
                chunks = split_text(item.content, CHUNK_TOKENS, CHUNK_OVERLAP_TOKENS)
                if self._trace_payloads:
                    logger.info(
                        "ingestion_chunks",
                        extra={
                            "item_type": item.type,
                            "title": item.title,
                            "chunk_count": len(chunks),
                            "chunks": [
                                {"position": position, "chars": len(chunk), "text": chunk}
                                for position, chunk in enumerate(chunks)
                            ],
                        },
                    )
                with record_duration(timings, "embedding_ms"):
                    embeddings = await self._gemini.embed_documents(chunks, item.title, TimeBudget(INGESTION_LIMITS))
                with record_duration(timings, "saving_ms"):
                    finished = await asyncio.to_thread(
                        self._items.mark_ready, saved.id, chunks, embeddings, self._gemini.embedding_model
                    )
            except AppError as error:
                failure = (error.code, error.message)
            except Exception:
                logger.exception("unexpected_error")
                failure = ("internal_error", INTERNAL_ERROR_MESSAGE)

            if failure:
                finished = await asyncio.to_thread(self._items.mark_failed, saved.id, *failure)
            self._broadcaster.publish(finished)
            logger.info(
                "item_processed",
                extra={
                    "status": "failed" if failure else "ready",
                    "failure_code": failure[0] if failure else None,
                    "chunks": len(chunks),
                    **timings,
                },
            )

    async def _load_page(self, item: ItemDetail, timings: dict[str, int]) -> ItemDetail:
        with record_duration(timings, "fetching_ms"):
            fetched = await self._page_fetcher.fetch(item.url)
        if self._trace_payloads:
            logger.info(
                "page_fetched",
                extra={
                    "url": item.url,
                    "bytes": len(fetched.body),
                    "is_html": fetched.is_html,
                    "charset": fetched.charset,
                },
            )
        with record_duration(timings, "extracting_ms"):
            page = await asyncio.to_thread(extract_page, fetched)
        title = _shorten_title(page.title) if page.title else None
        if self._trace_payloads:
            logger.info(
                "page_extracted",
                extra={
                    "url": item.url,
                    "title": title,
                    "original_chars": len(page.original),
                    "extracted_chars": len(page.text),
                    "extracted_text": page.text,
                },
            )
        return await asyncio.to_thread(self._items.save_page, item.id, title, page.text, page.original)


def _shorten_title(title: str) -> str:
    title = title.strip()
    if len(title) <= MAX_TITLE_LENGTH:
        return title
    return title[: MAX_TITLE_LENGTH - 1].rstrip() + "…"
