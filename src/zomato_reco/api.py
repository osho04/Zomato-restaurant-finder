"""HTTP API for the Next.js front end in web/ (a thin layer over RecommendationService).

    uvicorn zomato_reco.api:app --port 8000

Endpoints, all under /api:
    GET  /api/health           liveness and whether the data is loaded
    GET  /api/meta             everything the preference form needs
    POST /api/recommendations  preferences in, ranked recommendations out

Errors always have the shape ``{"error": {"code", "message", ...}}`` and never carry a traceback
or a rejected setting value. The browser does not call this API directly: the Next.js server
proxies /api/* to it, so no CORS is configured.

Edge cases: UI-01, UI-02, UI-09, UI-11, FREE-02, OPS-04, CFG-02 to CFG-06 (docs/edge-case.md).
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from zomato_reco.config import Settings
from zomato_reco.core.budget import display_range
from zomato_reco.core.candidate_selector import NO_MATCH_MESSAGE, InvalidPreferencesError
from zomato_reco.core.prompt_builder import MAX_EXTRA_PREFERENCES_CHARS
from zomato_reco.data.repository import RepositoryError
from zomato_reco.logging_config import configure_logging, get_logger
from zomato_reco.models import Budget, RecommendationResult, UserPreferences
from zomato_reco.services.recommender import (
    FAILURE_MESSAGE,
    RecommendationError,
    RecommendationService,
    create_service,
)

log = get_logger("api")

APP_NAME = "Table Finder"
HEADER_NOTE = "Covers restaurants in Bangalore. Data from a static Zomato dataset snapshot."
BUILD_COMMAND = "python scripts/build_data.py"
QUICK_PICKS = [
    "Family-friendly",
    "Quick service",
    "Outdoor seating",
    "Good for groups",
    "Great desserts",
]
CACHE_TTL_S = 600
CACHE_MAX_ENTRIES = 100
# Generous bound on the request body; the prompt builder applies the real limit (FREE-02).
MAX_EXTRA_INPUT_CHARS = 2000
MAX_CUISINES = 20


# ---------------------------------------------------------------- request / response models


class RecommendationRequest(BaseModel):
    """What the preference form sends."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    location: str = Field(min_length=1, max_length=200)
    budget: Budget
    cuisines: list[Annotated[str, Field(max_length=100)]] = Field(
        default_factory=list, max_length=MAX_CUISINES
    )
    min_rating: float = Field(default=0.0, ge=0.0, le=5.0, allow_inf_nan=False)  # 0 = any
    include_unrated: bool = False
    extra: str = Field(default="", max_length=MAX_EXTRA_INPUT_CHARS)
    picks: list[str] = Field(default_factory=list, max_length=len(QUICK_PICKS))

    def to_preferences(self) -> UserPreferences:
        unknown = [pick for pick in self.picks if pick not in QUICK_PICKS]
        if unknown:
            raise InvalidPreferencesError(f"Unknown quick pick: {unknown[0]}", QUICK_PICKS)
        return UserPreferences(
            location=self.location,
            budget=self.budget,
            cuisines=self.cuisines,
            min_rating=self.min_rating or None,
            include_unrated=self.include_unrated,
            extra_preferences=combine_wishes(self.extra, self.picks),
        )


class BudgetOption(BaseModel):
    value: Budget
    label: str
    range: str  # e.g. "₹301–600"


class Stats(BaseModel):
    restaurants: int
    neighbourhoods: int
    cuisines: int


class Meta(BaseModel):
    app_name: str
    header_note: str
    locations: list[str]
    default_location: str | None
    popular_locations: list[str]
    cuisines: list[str]
    budgets: list[BudgetOption]
    default_budget: Budget
    quick_picks: list[str]
    max_extra_chars: int
    stats: Stats


class RecommendationResponse(BaseModel):
    preferences: UserPreferences  # what the results answer (UI-03)
    result: RecommendationResult
    # Relaxation messages worth showing (the "no match" one is replaced by the empty state).
    notices: list[str]
    # Only for an empty result: where the user could look instead (UI-11).
    popular_locations: list[str]
    wishes_truncated: bool  # FREE-02


# ---------------------------------------------------------------- service and cache


@dataclass
class _Backend:
    service: RecommendationService | None = None
    settings: Settings | None = None
    setup_error: JSONResponse | None = None


class _ResultCache:
    """A small thread-safe TTL + LRU cache: one LLM call per preference set while it lasts."""

    def __init__(self, ttl_s: float, max_entries: int) -> None:
        self._ttl_s = ttl_s
        self._max_entries = max_entries
        self._items: OrderedDict[str, tuple[float, RecommendationResult]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> RecommendationResult | None:
        with self._lock:
            item = self._items.get(key)
            if item is None:
                return None
            stored_at, value = item
            if time.monotonic() - stored_at > self._ttl_s:
                del self._items[key]
                return None
            self._items.move_to_end(key)
            return value

    def put(self, key: str, value: RecommendationResult) -> None:
        with self._lock:
            self._items[key] = (time.monotonic(), value)
            self._items.move_to_end(key)
            while len(self._items) > self._max_entries:
                self._items.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


backend = _Backend()
cache = _ResultCache(CACHE_TTL_S, CACHE_MAX_ENTRIES)


def load_backend() -> None:
    """Build the service once per process (UI-13). A setup problem is kept and reported per call."""
    backend.service = backend.settings = backend.setup_error = None
    cache.clear()
    try:
        settings = Settings()
        configure_logging(settings.log_level)
        backend.service, backend.settings = create_service(settings), settings
    except RepositoryError as exc:  # UI-01, CFG-05, CFG-06
        log.error("api_data_not_ready", extra={"detail": str(exc)})
        backend.setup_error = _error(
            503,
            "data_not_ready",
            "The restaurant data isn't ready. Build it, then restart the API.",
            command=BUILD_COMMAND,
            detail=str(exc),
        )
    except ValidationError as exc:  # CFG-02 to CFG-04
        # Only setting names and messages: the rejected values could include secrets.
        problems = [
            f"{'.'.join(map(str, e['loc'])) or 'settings'}: {e['msg']}" for e in exc.errors()
        ]
        log.error("api_invalid_configuration", extra={"problems": problems})
        backend.setup_error = _error(
            503,
            "invalid_configuration",
            "Invalid configuration. Check your .env file and restart the API.",
            problems=problems,
        )


def _ready() -> tuple[RecommendationService, Settings] | JSONResponse:
    if backend.service is None or backend.settings is None:
        return backend.setup_error or _error(503, "not_ready", FAILURE_MESSAGE)
    return backend.service, backend.settings


def recommend(prefs: UserPreferences, service: RecommendationService) -> RecommendationResult:
    """Cached recommendations (UI-02). A fallback result is not kept, so the LLM is retried."""
    key = prefs.model_dump_json()
    cached = cache.get(key)
    if cached is not None:
        return cached
    result = service.recommend(prefs)
    if not (result.source == "fallback" and result.recommendations):
        cache.put(key, result)
    return result


def combine_wishes(typed: str, picks: list[str]) -> str:
    """One free-text preference. Typed text comes first, so a length cut spares it."""
    return ", ".join(part for part in [typed.strip(), *picks] if part)


def _error(status: int, code: str, message: str, **extra: object) -> JSONResponse:
    return JSONResponse(
        status_code=status, content={"error": {"code": code, "message": message, **extra}}
    )


# ---------------------------------------------------------------- app


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    load_backend()
    yield


app = FastAPI(
    title=f"{APP_NAME} API",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)


@app.exception_handler(RequestValidationError)
async def _invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
    fields = [".".join(str(part) for part in e["loc"] if part != "body") for e in exc.errors()]
    return _error(422, "invalid_request", "Some preferences are missing or invalid.", fields=fields)


@app.exception_handler(Exception)
async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
    # Never show a raw traceback (the Streamlit app's rule too).
    log.exception("api_unexpected_error", exc_info=exc)
    return _error(500, "internal_error", FAILURE_MESSAGE)


@app.get("/api/health")
def health() -> dict[str, object]:
    return {"status": "ok", "data_loaded": backend.service is not None}


@app.get("/api/meta", response_model=Meta)
def meta() -> Meta | JSONResponse:
    ready = _ready()
    if isinstance(ready, JSONResponse):
        return ready
    service, settings = ready
    repository = service.repository
    locations = repository.locations()
    popular = repository.popular_locations()
    return Meta(
        app_name=APP_NAME,
        header_note=HEADER_NOTE,  # OPS-04
        locations=locations,
        default_location=popular[0] if popular else (locations[0] if locations else None),
        popular_locations=popular,
        cuisines=repository.cuisines(),
        budgets=[
            BudgetOption(
                value=budget,
                label=budget.value.title(),
                range=display_range(
                    budget, settings.budget_low_max, settings.budget_medium_max
                ).removesuffix(" for two"),
            )
            for budget in Budget
        ],
        default_budget=Budget.MEDIUM,
        quick_picks=QUICK_PICKS,
        max_extra_chars=MAX_EXTRA_PREFERENCES_CHARS,
        stats=Stats(
            restaurants=len(repository),
            neighbourhoods=len(locations),
            cuisines=len(repository.cuisines()),
        ),
    )


@app.post("/api/recommendations", response_model=RecommendationResponse)
def recommendations(body: RecommendationRequest) -> RecommendationResponse | JSONResponse:
    ready = _ready()
    if isinstance(ready, JSONResponse):
        return ready
    service, _ = ready
    try:
        prefs = body.to_preferences()
        result = recommend(prefs, service)
    except InvalidPreferencesError as exc:
        return _error(422, "invalid_preferences", str(exc), suggestions=exc.suggestions)
    except ValidationError:
        return _error(422, "invalid_request", "Some preferences are missing or invalid.")
    except RecommendationError:
        return _error(500, "recommendation_failed", FAILURE_MESSAGE)
    return RecommendationResponse(
        preferences=prefs,
        result=result,
        notices=[m for m in result.relaxations if m != NO_MATCH_MESSAGE],  # UI-10
        popular_locations=[] if result.recommendations else service.repository.popular_locations(),
        wishes_truncated=len(prefs.extra_preferences) > MAX_EXTRA_PREFERENCES_CHARS,
    )
