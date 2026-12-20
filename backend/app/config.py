"""Limits, model names, tuning values and secrets."""

import sys
from pathlib import Path

from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    gemini_api_key: SecretStr = Field(min_length=1)


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        # Name only the settings: Pydantic's own message can include their values.
        names = ", ".join(str(problem["loc"][0]).upper() for problem in error.errors())
        sys.exit(f"Missing or invalid settings: {names}. Set them in .env, using .env.example as a guide.")
