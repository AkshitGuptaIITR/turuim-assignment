"""All Gemini calls, with the retry, error and logging rules from D18."""

import asyncio
import json
import logging
import math
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TypeVar

import httpx2
from google import genai
from google.genai import types
from google.genai.errors import APIError, UnknownApiResponseError
from pydantic import BaseModel

from app.config import EMBEDDING_BATCH_SIZE, EMBEDDING_DIMENSIONS, CallLimits, Settings
from app.errors import AppError, ProviderError, ProviderRateLimited, ProviderTimeout

logger = logging.getLogger(__name__)

Response = TypeVar("Response", types.EmbedContentResponse, types.GenerateContentResponse)
Result = TypeVar("Result")
Schema = TypeVar("Schema", bound=BaseModel)

TIMEOUT_MESSAGE = "The AI service took too long to respond. Please try again."
UNUSABLE_MESSAGE = "The AI service gave an unusable answer. Please try again."

BLOCKED_FINISH_REASONS = {
    types.FinishReason.SAFETY,
    types.FinishReason.RECITATION,
    types.FinishReason.BLOCKLIST,
    types.FinishReason.PROHIBITED_CONTENT,
    types.FinishReason.SPII,
}


class TimeBudget:
    """The time left for one question or one saved item, shared by all of its Gemini calls."""

    def __init__(self, limits: CallLimits) -> None:
        self.limits = limits
        self._deadline = time.monotonic() + limits.total_seconds

    def remaining(self) -> float:
        return self._deadline - time.monotonic()


class UnusableResponse(Exception):
    """The response is cut off, or isn't what we asked for."""


class BlockedResponse(Exception):
    """Gemini's safety filter stopped the request."""


UNUSABLE_ERRORS = (UnusableResponse, UnknownApiResponseError, json.JSONDecodeError)

# Anything else is a bug in our code, so it isn't retried or blamed on Gemini.
EXPECTED_ERRORS = (APIError, TimeoutError, httpx2.RequestError, BlockedResponse, *UNUSABLE_ERRORS)


@dataclass
class Failure:
    outcome: str
    error: AppError
    max_retries: float = 0  # math.inf means only the budget limits it.
    suggested_wait: float | None = None


class Gemini:
    def __init__(self, settings: Settings, client: genai.Client | None = None) -> None:
        # The library doesn't retry unless asked to, so the only retries are the ones in _call.
        self._client = client or genai.Client(api_key=settings.gemini_api_key.get_secret_value())
        self.embedding_model = settings.embedding_model
        self._answer_model = settings.answer_model
        self._trace_payloads = settings.log_trace_payloads

    async def embed_question(self, question: str, budget: TimeBudget) -> list[float]:
        vectors = await self._embed("embed_question", [f"task: question answering | query: {question}"], budget)
        return vectors[0]

    async def embed_documents(self, texts: list[str], title: str | None, budget: TimeBudget) -> list[list[float]]:
        documents = [f"title: {title or 'none'} | text: {text}" for text in texts]
        vectors: list[list[float]] = []
        for start in range(0, len(documents), EMBEDDING_BATCH_SIZE):
            vectors += await self._embed("embed_document", documents[start : start + EMBEDDING_BATCH_SIZE], budget)
        return vectors

    async def generate(
        self, operation: str, instructions: str, prompt: str, schema: type[Schema], budget: TimeBudget
    ) -> Schema:
        """Returns an answer that matches `schema`. `operation` names the call in the logs."""
        config = types.GenerateContentConfig(
            system_instruction=instructions, response_mime_type="application/json", response_schema=schema
        )

        def read(response: types.GenerateContentResponse) -> Schema:
            reason = _finish_reason(response)
            if self._trace_payloads:
                parsed = response.parsed.model_dump() if isinstance(response.parsed, BaseModel) else None
                logger.info(
                    "ai_response",
                    extra={
                        "operation": operation,
                        "model": self._answer_model,
                        "finish_reason": reason.value if reason else None,
                        "parsed": parsed,
                        "raw_text": response.text,
                    },
                )
            blocked = response.prompt_feedback and response.prompt_feedback.block_reason
            if blocked or reason in BLOCKED_FINISH_REASONS:
                raise BlockedResponse
            if reason != types.FinishReason.STOP or not isinstance(response.parsed, schema):
                raise UnusableResponse
            return response.parsed

        if self._trace_payloads:
            logger.info(
                "ai_prompt",
                extra={
                    "operation": operation,
                    "model": self._answer_model,
                    "schema": schema.__name__,
                    "system_instruction": instructions,
                    "prompt": prompt,
                },
            )
        return await self._call(
            operation,
            self._answer_model,
            budget,
            lambda: self._client.aio.models.generate_content(model=self._answer_model, contents=prompt, config=config),
            read,
        )

    async def _embed(self, operation: str, texts: list[str], budget: TimeBudget) -> list[list[float]]:
        # Each text needs its own Content: a plain list of strings returns one combined vector.
        contents = [types.Content(parts=[types.Part(text=text)]) for text in texts]
        config = types.EmbedContentConfig(output_dimensionality=EMBEDDING_DIMENSIONS)

        def read(response: types.EmbedContentResponse) -> list[list[float]]:
            vectors = [embedding.values or [] for embedding in response.embeddings or []]
            if self._trace_payloads:
                logger.info(
                    "ai_response",
                    extra={
                        "operation": operation,
                        "model": self.embedding_model,
                        "vectors_count": len(vectors),
                        "dimensions": len(vectors[0]) if vectors else 0,
                    },
                )
            if len(vectors) != len(texts) or any(len(vector) != EMBEDDING_DIMENSIONS for vector in vectors):
                raise UnusableResponse
            return vectors

        if self._trace_payloads:
            logger.info(
                "ai_prompt",
                extra={
                    "operation": operation,
                    "model": self.embedding_model,
                    "dimensions": EMBEDDING_DIMENSIONS,
                    "texts": texts,
                },
            )
        return await self._call(
            operation,
            self.embedding_model,
            budget,
            lambda: self._client.aio.models.embed_content(
                model=self.embedding_model, contents=contents, config=config
            ),
            read,
        )

    async def _call(
        self,
        operation: str,
        model: str,
        budget: TimeBudget,
        send: Callable[[], Awaitable[Response]],
        read: Callable[[Response], Result],
    ) -> Result:
        """Sends one request, retrying temporary failures while the budget allows."""
        attempt = 0
        while True:
            if budget.remaining() <= 0:
                raise ProviderTimeout(TIMEOUT_MESSAGE)
            attempt += 1
            response = None
            started_at = time.perf_counter()
            fields = {"operation": operation, "model": model, "attempt": attempt}
            try:
                async with asyncio.timeout(min(budget.limits.attempt_seconds, budget.remaining())):
                    response = await send()
                result = read(response)
            except EXPECTED_ERRORS as error:
                failure = self._classify(error, model)
                wait = (failure.suggested_wait or 2 ** (attempt - 1)) + random.uniform(0, 1)
                will_retry = (
                    attempt <= min(failure.max_retries, budget.limits.max_retries) and wait < budget.remaining()
                )
                logger.log(
                    logging.WARNING if will_retry else logging.ERROR,
                    "ai_call",
                    extra={
                        **fields,
                        **_response_fields(response, started_at),
                        "outcome": failure.outcome,
                        "provider_status": error.code if isinstance(error, APIError) else None,
                        "retry_in_ms": round(wait * 1000) if will_retry else None,
                    },
                )
                if not will_retry:
                    raise failure.error from error
                await asyncio.sleep(wait)
            else:
                logger.info(
                    "ai_call",
                    extra={
                        **fields,
                        **_response_fields(response, started_at),
                        "outcome": "ok",
                        "provider_status": 200,
                        "retry_in_ms": None,
                    },
                )
                return result

    def _classify(self, error: Exception, model: str) -> Failure:
        """The failure table in D18."""
        timed_out = Failure("timeout", ProviderTimeout(TIMEOUT_MESSAGE), math.inf)
        unavailable = Failure(
            "unavailable", ProviderError("The AI service is unavailable right now. Please try again."), math.inf
        )

        if isinstance(error, (TimeoutError, httpx2.TimeoutException)):
            return timed_out
        if isinstance(error, UNUSABLE_ERRORS):
            return Failure("unusable", ProviderError(UNUSABLE_MESSAGE), 1)
        if isinstance(error, BlockedResponse):
            return Failure("blocked", ProviderError("The AI service wouldn't process this content."))
        if not isinstance(error, APIError):
            return unavailable

        details = _error_details(error)
        if error.code == 429:
            if any("PerDay" in str(violation.get("quotaId")) for violation in _quota_violations(details)):
                message = "The daily AI limit is used up. You can still read your saved items. Try again tomorrow."
                return Failure("daily_limit", ProviderRateLimited(message, None))
            wait = _suggested_wait(details)
            when = f"in {math.ceil(wait)} seconds" if wait else "in a minute"
            busy = ProviderRateLimited(f"The AI service is busy. Please try again {when}.", wait)
            return Failure("rate_limited", busy, math.inf, wait)
        if error.code in (401, 403) or any(detail.get("reason") == "API_KEY_INVALID" for detail in details):
            message = "The AI service rejected the API key. Check GEMINI_API_KEY in the .env file."
            return Failure("invalid_key", ProviderError(message))
        if error.code == 404:
            setting = "EMBEDDING_MODEL" if model == self.embedding_model else "ANSWER_MODEL"
            message = f"The AI service doesn't have the model '{model}'. Check {setting} in the .env file."
            return Failure("unknown_model", ProviderError(message))
        if error.code in (408, 504):
            return timed_out
        if error.code >= 500:
            return unavailable
        return Failure("rejected", ProviderError("The AI service couldn't process this request."))


def _finish_reason(response: types.GenerateContentResponse) -> types.FinishReason | None:
    return response.candidates[0].finish_reason if response.candidates else None


def _response_fields(response: Response | None, started_at: float) -> dict:
    fields = {
        "duration_ms": round((time.perf_counter() - started_at) * 1000),
        "input_tokens": None,
        "output_tokens": None,
        "finish_reason": None,
    }
    if isinstance(response, types.GenerateContentResponse):
        if usage := response.usage_metadata:
            fields["input_tokens"] = usage.prompt_token_count
            # Thinking counts as output, because it's billed as output.
            fields["output_tokens"] = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
        if reason := _finish_reason(response):
            fields["finish_reason"] = reason.value
    return fields


def _error_details(error: APIError) -> list[dict]:
    try:
        return _only_dicts(error.details["error"]["details"])
    except (KeyError, TypeError):
        return []


def _quota_violations(details: list[dict]) -> list[dict]:
    return [violation for detail in details for violation in _only_dicts(detail.get("violations"))]


def _only_dicts(value: object) -> list[dict]:
    """Error bodies come from outside, so a malformed one must not crash the error handling."""
    return [entry for entry in value if isinstance(entry, dict)] if isinstance(value, list) else []


def _suggested_wait(details: list[dict]) -> float | None:
    """Gemini sends this as text, such as "34.07s"."""
    for detail in details:
        try:
            return float(str(detail["retryDelay"]).removesuffix("s"))
        except (KeyError, ValueError):
            continue
    return None
