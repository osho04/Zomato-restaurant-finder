"""RecommendationService: orchestrates one request end to end (architecture section 5.9).

select -> build prompt -> LLM -> validate, with the deterministic fallback whenever the LLM path
fails. The service is synchronous and keeps no per-request state, so one instance can be shared
between users (UI-13).

Each request writes one ``recommendation_request`` log line (architecture section 8.4). It carries
a hash of the preferences, never the raw free text (FREE-11).

Edge cases: LLM-10, FB-04, FILT-27, SVC-01, SVC-02, OPS-03 (docs/edge-case.md).
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable, Sequence
from typing import Literal

from zomato_reco.config import Settings, get_settings
from zomato_reco.core import fallback, validator
from zomato_reco.core.candidate_selector import CandidateSelector
from zomato_reco.core.prompt_builder import PROMPT_VERSION, PromptBuilder
from zomato_reco.data.repository import RestaurantRepository
from zomato_reco.llm import LLMClient, LLMError, create_llm_client
from zomato_reco.logging_config import add_request_fields, get_logger, request_context
from zomato_reco.models import (
    Candidate,
    LLMResponse,
    Recommendation,
    RecommendationResult,
    SelectionResult,
    UserPreferences,
)

log = get_logger(__name__)

Validate = Callable[
    [LLMResponse, Sequence[Candidate], int], tuple[list[Recommendation], str | None]
]
RankFallback = Callable[[Sequence[Candidate], int], list[Recommendation]]

FAILURE_MESSAGE = "Something went wrong, please try again."


class RecommendationError(RuntimeError):
    """Nothing could be produced, not even the fallback ranking (FB-04)."""


class RecommendationService:
    def __init__(
        self,
        *,
        repository: RestaurantRepository,
        selector: CandidateSelector,
        prompt_builder: PromptBuilder,
        llm: LLMClient,
        settings: Settings,
        validate: Validate = validator.validate,
        rank_fallback: RankFallback = fallback.rank,
    ) -> None:
        self.repository = repository  # public: front ends need locations() and cuisines()
        self._selector = selector
        self._prompt_builder = prompt_builder
        self._llm = llm
        self._settings = settings
        self._validate = validate
        self._rank_fallback = rank_fallback

    def recommend(self, prefs: UserPreferences) -> RecommendationResult:
        """Recommendations for ``prefs``.

        An empty selection gives an empty result whose ``relaxations`` explain why; the LLM is
        not called. Any failure on the LLM path gives ``source="fallback"``.

        Raises :class:`~zomato_reco.core.candidate_selector.InvalidPreferencesError` for
        preferences that can't be searched, and :class:`RecommendationError` if even the
        fallback fails.
        """
        started = time.perf_counter()
        with request_context() as fields:
            fields["prefs_hash"] = preferences_hash(prefs)
            selection = self._selector.select(prefs)
            fields["candidates"] = len(selection.candidates)
            fields["relaxations"] = len(selection.relaxations)
            if selection.relaxations:
                fields["relaxation_messages"] = " | ".join(selection.relaxations)

            recommendations: list[Recommendation] = []
            summary: str | None = None
            # An empty result has no AI explanations either, so it counts as "fallback".
            source: Literal["llm", "fallback"] = "fallback"
            if selection.candidates:  # SVC-01, FILT-27: otherwise there is nothing to rank
                ranked = self._rank_with_llm(prefs, selection)
                if ranked is None:
                    recommendations = self._fall_back(selection.candidates)
                else:
                    recommendations, summary = ranked
                    source = "llm"

            result = RecommendationResult(
                recommendations=recommendations,
                summary=summary,
                relaxations=selection.relaxations,
                source=source,
                latency_ms=_elapsed_ms(started),  # SVC-02: includes any fallback
            )
            fields.update(source=source, results=len(recommendations), latency_ms=result.latency_ms)
            log.info("recommendation_request", extra=fields)
        return result

    # ------------------------------------------------------------------ steps

    def _rank_with_llm(
        self, prefs: UserPreferences, selection: SelectionResult
    ) -> tuple[list[Recommendation], str | None] | None:
        """``(recommendations, summary)`` from the LLM, or ``None`` if the fallback is needed."""
        add_request_fields(
            provider=self._settings.llm_provider,
            model=self._settings.llm_model if self._settings.llm_provider != "fake" else "fake",
            prompt_version=PROMPT_VERSION,
        )
        try:
            system, user = self._prompt_builder.build(prefs, selection)
            called = time.perf_counter()
            try:
                response = self._llm.rank(system, user)
            finally:
                add_request_fields(llm_ms=_elapsed_ms(called))
            return self._validate(response, selection.candidates, self._settings.top_n)
        except (LLMError, validator.ValidationEmptyError) as exc:
            add_request_fields(fallback_reason=type(exc).__name__)
            log.warning("llm_fallback", extra={"reason": type(exc).__name__, "detail": str(exc)})
        except Exception as exc:  # LLM-10: a bug must not reach the user as a traceback
            add_request_fields(fallback_reason=type(exc).__name__)
            log.exception("llm_unexpected_error", extra={"reason": type(exc).__name__})
        return None

    def _fall_back(self, candidates: Sequence[Candidate]) -> list[Recommendation]:
        try:
            return self._rank_fallback(candidates, self._settings.top_n)
        except Exception as exc:  # FB-04
            log.exception("fallback_failed", extra={"reason": type(exc).__name__})
            raise RecommendationError(FAILURE_MESSAGE) from exc


def create_service(
    settings: Settings | None = None,
    repository: RestaurantRepository | None = None,
    llm: LLMClient | None = None,
) -> RecommendationService:
    """Wire up a service from settings. Entry points call this once.

    Raises :class:`~zomato_reco.data.repository.RepositoryError` if the dataset can't be loaded.
    """
    settings = settings or get_settings()
    repository = repository or RestaurantRepository.load(settings=settings)
    return RecommendationService(
        repository=repository,
        selector=CandidateSelector(repository, settings),
        prompt_builder=PromptBuilder(settings),
        llm=llm or create_llm_client(settings),
        settings=settings,
    )


def preferences_hash(prefs: UserPreferences) -> str:
    """A short, stable fingerprint, so requests can be compared without logging their text."""
    return hashlib.sha256(prefs.model_dump_json().encode("utf-8")).hexdigest()[:12]


def _elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
