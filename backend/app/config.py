"""Limits, model names, tuning values and secrets."""

import sys
from dataclasses import dataclass
from pathlib import Path

from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]

MAX_NOTE_LENGTH = 20_000
MAX_TITLE_LENGTH = 100
PREVIEW_LENGTH = 200
MAX_QUESTION_LENGTH = 1_000

MAX_URL_LENGTH = 2_048
MAX_PAGE_BYTES = 5_000_000
MAX_REDIRECTS = 5
MAX_PAGE_TEXT_LENGTH = 200_000
MIN_PAGE_TEXT_LENGTH = 100  # Less than this is usually a page that needs JavaScript.
PAGE_TIMEOUT_SECONDS = 10  # For the whole download, including redirects.
PAGE_CONNECT_TIMEOUT_SECONDS = 3  # For each address, so there's time to try the next one.

CHUNK_TOKENS = 500
CHUNK_OVERLAP_TOKENS = 50
# Kept low to stay within the free tier's per-minute limits.
MAX_CONCURRENT_INGESTIONS = 2

MAX_RETRIEVED_CHUNKS = 5
# From the evaluation: the weakest chunk that an answer needed scored 0.605. It depends on the embedding model.
MIN_SCORE = 0.58

EMBEDDING_DIMENSIONS = 768
EMBEDDING_BATCH_SIZE = 50
# How many earlier question-and-answer pairs are used to understand a follow-up question (D14).
REWRITE_HISTORY_PAIRS = 3


@dataclass(frozen=True)
class CallLimits:
    """How long to keep trying Gemini (D18)."""

    max_retries: int
    attempt_seconds: float
    total_seconds: float


QUESTION_LIMITS = CallLimits(max_retries=2, attempt_seconds=15, total_seconds=45)
INGESTION_LIMITS = CallLimits(max_retries=4, attempt_seconds=30, total_seconds=180)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore", str_strip_whitespace=True)

    gemini_api_key: SecretStr = Field(min_length=1)
    embedding_model: str = Field("gemini-embedding-2", min_length=1)
    answer_model: str = Field("gemini-3.5-flash-lite", min_length=1)
    database_path: Path = PROJECT_ROOT / "knowledge_inbox.db"
    log_trace_payloads: bool = False


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        # Name only the settings: Pydantic's own message can include their values.
        names = ", ".join(str(problem["loc"][0]).upper() for problem in error.errors())
        sys.exit(f"Missing or invalid settings: {names}. Set them in .env, using .env.example as a guide.")
