"""Application settings, loaded from environment variables and an optional ``.env`` file.

See docs/architecture.md section 7 for the meaning of each setting.
Edge cases covered here: CFG-01 to CFG-04 and PIPE-07 (docs/edge-case.md).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, PositiveFloat, PositiveInt, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# src/zomato_reco/config.py -> project root is three levels up.
PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]

LLMProvider = Literal["groq", "fake"]
LLMEffort = Literal["low", "medium", "high"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class Settings(BaseSettings):
    """Typed configuration. Environment variable names are the field names in upper case."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---- LLM ----
    # SecretStr keeps the key out of repr()/logs (OPS-01). Missing key is allowed here:
    # the app still runs and falls back to deterministic ranking (LLM-01).
    groq_api_key: SecretStr | None = None
    llm_provider: LLMProvider = "groq"
    # Must support strict structured outputs on Groq.
    llm_model: str = Field(default="openai/gpt-oss-120b", min_length=1)
    llm_effort: LLMEffort = "medium"
    llm_max_tokens: PositiveInt = 4000
    llm_timeout_s: PositiveFloat = 30.0

    # ---- Recommendation behaviour ----
    top_n: PositiveInt = 5
    max_candidates: PositiveInt = 20
    min_candidates: PositiveInt = 5

    # ---- Budget bands (approximate cost for two, INR) ----
    budget_low_max: PositiveInt = 300
    budget_medium_max: PositiveInt = 600

    # ---- Scoring ----
    rating_vote_threshold: PositiveInt = 50

    # ---- Data ----
    data_path: Path = Path("data/processed/restaurants.parquet")
    raw_data_dir: Path = Path("data/raw")
    hf_dataset_repo: str = "ManikaSaini/zomato-restaurant-recommendation"
    # Pinned so upstream changes can't silently alter the data (PIPE-04).
    hf_dataset_revision: str = "5738e9eda2fad49ad51c6e0ed26e761d9b947133"

    # ---- Logging ----
    log_level: LogLevel = "INFO"

    # ------------------------------------------------------------------ validators

    @field_validator("llm_provider", "llm_effort", mode="before")
    @classmethod
    def _lowercase(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("log_level", mode="before")
    @classmethod
    def _uppercase(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("groq_api_key", mode="before")
    @classmethod
    def _blank_key_is_none(cls, value: object) -> object:
        # An empty GROQ_API_KEY= line in .env means "not set".
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("data_path", "raw_data_dir")
    @classmethod
    def _resolve_against_project_root(cls, value: Path) -> Path:
        # Relative paths are anchored to the project root, not the current directory (PIPE-07).
        return value if value.is_absolute() else (PROJECT_ROOT / value).resolve()

    @model_validator(mode="after")
    def _check_consistency(self) -> Settings:
        # Cross-field checks (CFG-03): fail at startup with a clear message.
        errors: list[str] = []
        if self.budget_low_max >= self.budget_medium_max:
            errors.append(
                f"BUDGET_LOW_MAX ({self.budget_low_max}) must be less than "
                f"BUDGET_MEDIUM_MAX ({self.budget_medium_max})"
            )
        if self.top_n > self.max_candidates:
            errors.append(
                f"TOP_N ({self.top_n}) must not exceed MAX_CANDIDATES ({self.max_candidates})"
            )
        if self.min_candidates > self.max_candidates:
            errors.append(
                f"MIN_CANDIDATES ({self.min_candidates}) must not exceed "
                f"MAX_CANDIDATES ({self.max_candidates})"
            )
        if errors:
            raise ValueError("; ".join(errors))
        return self

    # ------------------------------------------------------------------ helpers

    @property
    def has_api_key(self) -> bool:
        return self.groq_api_key is not None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings instance. Tests should build ``Settings(...)`` directly instead."""
    return Settings()
