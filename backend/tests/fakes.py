"""Stand-ins for Gemini, with Google's real response and error types, and for web pages. Nothing uses the network."""

import asyncio
from collections.abc import Callable
from types import SimpleNamespace

from google.genai import types
from google.genai.errors import ClientError, ServerError
from pydantic import BaseModel

from app.web.page_fetcher import FetchedPage


class Answer(BaseModel):
    answer: str


class FakeModels:
    """Plays back one outcome per call: an exception to raise, or a response to return.
    Once they run out, every call succeeds."""

    def __init__(self, outcomes: list) -> None:
        self.outcomes = outcomes
        self.calls: list[dict] = []
        self.embed_text: Callable[[str], list[float]] = lambda text: [1.0] + [0.0] * 767
        self.client = SimpleNamespace(aio=SimpleNamespace(models=self))

    async def _next(self, **call):
        self.calls.append(call)
        outcome = self.outcomes.pop(0) if self.outcomes else None
        if outcome == "hang":
            await asyncio.Event().wait()
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    async def embed_content(self, **call):
        return await self._next(**call) or types.EmbedContentResponse(
            embeddings=[
                types.ContentEmbedding(values=self.embed_text(content.parts[0].text)) for content in call["contents"]
            ]
        )

    async def generate_content(self, **call):
        return await self._next(**call) or answer()


class FakePages:
    """Takes the place of PageFetcher. Each URL has a page to return, or an exception to raise."""

    def __init__(self) -> None:
        self.by_url: dict[str, FetchedPage | Exception] = {}

    async def fetch(self, url: str) -> FetchedPage:
        page = self.by_url[url]
        if isinstance(page, Exception):
            raise page
        return page


def embeddings(count: int, dimensions: int = 768) -> types.EmbedContentResponse:
    return types.EmbedContentResponse(embeddings=[types.ContentEmbedding(values=[0.5] * dimensions)] * count)


def answer(finish_reason: str = "STOP", parsed: BaseModel | None = Answer(answer="42")) -> types.GenerateContentResponse:
    response = types.GenerateContentResponse(
        candidates=[types.Candidate(finish_reason=finish_reason)],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=52, candidates_token_count=24, thoughts_token_count=158
        ),
    )
    response.parsed = parsed
    return response


def blocked_prompt() -> types.GenerateContentResponse:
    feedback = types.GenerateContentResponsePromptFeedback(block_reason="SAFETY")
    return types.GenerateContentResponse(prompt_feedback=feedback)


def api_error(code: int, *details: dict) -> ClientError | ServerError:
    kind = ServerError if code >= 500 else ClientError
    return kind(code, {"error": {"code": code, "message": "from Google", "status": "X", "details": list(details)}})


def rate_limit(quota_id: str, retry_delay: str | None = None) -> ClientError:
    details = [{"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaId": quota_id}]}]
    if retry_delay:
        details.append({"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry_delay})
    return api_error(429, *details)


PER_MINUTE = "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"
PER_DAY = "GenerateRequestsPerDayPerProjectPerModel-FreeTier"
