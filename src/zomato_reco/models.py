"""Pydantic domain models (docs/architecture.md section 4).

Edge cases covered here: IN-05, IN-10, IN-11, IN-34 (docs/edge-case.md).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, field_validator

# Version of the restaurants.parquet schema. Stored in the Parquet metadata by the pipeline and
# checked by the repository on load; bump it whenever the schema or cleaning rules change (CFG-05).
SCHEMA_VERSION = 1


class Budget(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @classmethod
    def _missing_(cls, value: object) -> Budget | None:
        # Accept any case and surrounding whitespace: "Medium", " HIGH " (IN-10).
        if isinstance(value, str):
            normalized = value.strip().lower()
            for member in cls:
                if member.value == normalized:
                    return member
        return None


# ---------------------------------------------------------------------------- input


class UserPreferences(BaseModel):
    """What the user asked for."""

    model_config = ConfigDict(str_strip_whitespace=True)

    location: str = Field(min_length=1)  # IN-05: required, non-blank
    budget: Budget
    cuisines: list[str] = Field(default_factory=list)  # empty = any cuisine
    min_rating: float | None = Field(default=None, ge=0.0, le=5.0, allow_inf_nan=False)  # IN-34
    include_unrated: bool = False
    # Free text. Not length-limited here: the prompt builder truncates it (FREE-02).
    extra_preferences: str = ""

    @field_validator("cuisines")
    @classmethod
    def _drop_blank_cuisines(cls, value: list[str]) -> list[str]:
        return [c.strip() for c in value if c and c.strip()]


# ---------------------------------------------------------------------------- data


class Restaurant(BaseModel):
    """One row of data/processed/restaurants.parquet (architecture section 3.2)."""

    id: str
    name: str
    address: str
    location: str
    # One restaurant can be listed under several areas (listed_in(city)), see edge case DUP-02.
    areas: list[str] = Field(default_factory=list)
    cuisines: list[str] = Field(default_factory=list)
    rest_types: list[str] = Field(default_factory=list)
    listing_types: list[str] = Field(default_factory=list)
    rating: float | None = Field(default=None, ge=0.0, le=5.0)  # None = unrated ("NEW")
    votes: NonNegativeInt = 0
    cost_for_two: int | None = Field(default=None, gt=0)
    budget_band: Budget | None = None
    online_order: bool = False
    book_table: bool = False
    dishes_liked: list[str] = Field(default_factory=list)
    review_snippets: list[str] = Field(default_factory=list)
    score: float = 0.0

    @property
    def is_unrated(self) -> bool:
        return self.rating is None


class Candidate(BaseModel):
    """A restaurant as presented to the LLM, identified by a short prompt-local ref."""

    ref: str = Field(pattern=r"^R[1-9]\d*$")  # "R1", "R2", …
    restaurant: Restaurant


class SelectionResult(BaseModel):
    candidates: list[Candidate] = Field(default_factory=list)
    # Human-readable, e.g. "Minimum rating lowered from 4.5 to 4.0".
    relaxations: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------- LLM output
# These two models are also the structured-output schema sent to the LLM, so they stay
# simple (no custom validators); content checks happen in core/validator.py.


class LLMPick(BaseModel):
    ref: str
    rank: int
    explanation: str


class LLMResponse(BaseModel):
    recommendations: list[LLMPick]
    summary: str | None = None


# ---------------------------------------------------------------------------- final output


class Recommendation(BaseModel):
    rank: int = Field(ge=1)
    restaurant: Restaurant  # facts always come from the dataset, never from the LLM
    explanation: str
    # False for cards filled in from the score order or by the fallback ranker, so the UI
    # can mark them "not AI-explained" (implementation plan, Phase 5).
    ai_explained: bool = True


class RecommendationResult(BaseModel):
    recommendations: list[Recommendation] = Field(default_factory=list)
    summary: str | None = None
    relaxations: list[str] = Field(default_factory=list)
    source: Literal["llm", "fallback"]
    latency_ms: NonNegativeInt = 0
