"""Hard filters, relaxation ladder, pre-rank and cap (architecture section 5.4).

Selection is deterministic: the same preferences and data always give the same candidates.
Free-text ``extra_preferences`` are never applied here; the LLM weighs them.

Edge cases: IN-02 to IN-37, FILT-01 to FILT-30, SCORE-06 (docs/edge-case.md).
"""

from __future__ import annotations

import difflib
from collections.abc import Sequence
from dataclasses import dataclass, replace

import pandas as pd

from zomato_reco.config import Settings
from zomato_reco.core.budget import adjacent_bands, display_range
from zomato_reco.data.repository import RestaurantRepository
from zomato_reco.ingestion.cleaner import normalize_item
from zomato_reco.logging_config import get_logger
from zomato_reco.models import Budget, Candidate, SelectionResult, UserPreferences

log = get_logger(__name__)

RATING_STEP = 0.5
SUGGESTION_CUTOFF = 0.75  # difflib similarity needed for "Did you mean …?"
CITY_NAMES = frozenset({"bangalore", "bengaluru"})
NO_MATCH_MESSAGE = (
    "No restaurants match, even after relaxing your filters. Try a different location or budget."
)

# Ties in score: more votes first, then name, then id (SCORE-06).
_SORT_COLUMNS = ["score", "votes", "name", "id"]
_SORT_ASCENDING = [False, False, True, True]


class InvalidPreferencesError(ValueError):
    """The preferences can't be searched. ``suggestions`` lists values the user could use."""

    def __init__(self, message: str, suggestions: Sequence[str] = ()) -> None:
        super().__init__(message)
        self.suggestions = list(suggestions)


@dataclass(frozen=True)
class _Filters:
    """The filters in force at one rung of the relaxation ladder."""

    location: str
    budgets: tuple[Budget, ...]
    cuisines: tuple[str, ...]  # display form; empty = any
    min_rating: float | None
    include_unrated: bool
    include_nearby: bool = False


class CandidateSelector:
    def __init__(self, repository: RestaurantRepository, settings: Settings) -> None:
        self._repository = repository
        self._settings = settings

    def select(self, prefs: UserPreferences) -> SelectionResult:
        """Filter, relax if there are fewer than ``MIN_CANDIDATES`` matches, rank and cap.

        Raises :class:`InvalidPreferencesError` for an unknown location or a bad rating.
        """
        filters = _Filters(
            location=self._resolve_location(prefs.location),
            budgets=(prefs.budget,),
            cuisines=self._requested_cuisines(prefs.cuisines),
            min_rating=self._checked_rating(prefs.min_rating),
            include_unrated=prefs.include_unrated,
        )
        matches = self._query(filters)
        stricter = matches.iloc[0:0]  # matches found before the latest relaxation
        relaxations: list[str] = []

        # Order matters: location is relaxed last (wrong neighbourhood is the worst mismatch).
        ladder = (self._lower_rating, self._widen_budget, self._drop_cuisine, self._widen_location)
        for step in ladder:
            if len(matches) >= self._settings.min_candidates:
                break
            relaxed = step(filters, len(matches))
            if relaxed is None:  # not applicable: skip silently (FILT-25)
                continue
            filters, message = relaxed
            stricter, matches = matches, self._query(filters)
            relaxations.append(message)

        if matches.empty:
            relaxations.append(NO_MATCH_MESSAGE)

        chosen = self._rank_and_cap(matches, stricter)
        candidates = [
            Candidate(ref=f"R{i}", restaurant=restaurant)
            for i, restaurant in enumerate(self._repository.to_restaurants(chosen), start=1)
        ]
        log.debug(
            "candidates_selected",
            extra={
                "location": filters.location,
                "matches": len(matches),
                "candidates": len(candidates),
                "relaxations": len(relaxations),
            },
        )
        return SelectionResult(candidates=candidates, relaxations=relaxations)

    # ------------------------------------------------------------------ input

    def _resolve_location(self, text: str) -> str:
        canonical = self._repository.resolve_location(text)
        if canonical:
            return canonical
        key = normalize_item(text)
        if key in CITY_NAMES:  # IN-06
            names = self._repository.locations()
            raise InvalidPreferencesError(
                f"Pick a neighbourhood in Bangalore, not the whole city. Available: "
                f"{', '.join(names)}.",
                names,
            )
        by_key = {normalize_item(name): name for name in self._repository.locations()}
        close = [
            by_key[k] for k in difflib.get_close_matches(key, by_key, n=3, cutoff=SUGGESTION_CUTOFF)
        ]
        if close:  # IN-04: suggest, never match a typo silently
            hint, suggestions = f"Did you mean {_join_or(close)}?", close
        else:
            suggestions = self._repository.popular_locations()
            hint = f"Try one of: {', '.join(suggestions)}."
        raise InvalidPreferencesError(
            f"Unknown location {text!r}. We only cover Bangalore neighbourhoods. {hint}",
            suggestions,
        )

    def _requested_cuisines(self, requested: Sequence[str]) -> tuple[str, ...]:
        """Deduplicated cuisines in display form. Unknown names are kept (they match nothing)."""
        chosen: dict[str, str] = {}
        for name in requested:
            key = normalize_item(name)
            if key:
                chosen.setdefault(key, self._repository.resolve_cuisine(name) or name.strip())
        everything = {normalize_item(c) for c in self._repository.cuisines()}
        if everything and everything <= chosen.keys():  # IN-26
            return ()
        return tuple(chosen.values())

    @staticmethod
    def _checked_rating(value: float | None) -> float | None:
        if value is None:
            return None
        if not 0.0 <= value <= 5.0:  # also rejects NaN; guards unvalidated model copies
            raise InvalidPreferencesError(f"Minimum rating must be between 0 and 5, got {value}.")
        return round(value, 1)  # IN-35

    # ------------------------------------------------------------------ relaxation ladder
    # Each step returns (new filters, message), or None if it doesn't apply.

    def _lower_rating(self, filters: _Filters, found: int) -> tuple[_Filters, str] | None:
        current = filters.min_rating
        if current is None or current <= 0:
            return None
        lowered = round(max(0.0, current - RATING_STEP), 1)
        message = f"{_found(found)} at {current:.1f}+. Showing {lowered:.1f}+."
        return replace(filters, min_rating=lowered), message

    def _widen_budget(self, filters: _Filters, found: int) -> tuple[_Filters, str]:
        extra = adjacent_bands(filters.budgets[0])
        described = " and ".join(f"{band.value}-budget ({self._range(band)})" for band in extra)
        message = f"Also including {described} options."
        return replace(filters, budgets=filters.budgets + extra), message

    def _drop_cuisine(self, filters: _Filters, found: int) -> tuple[_Filters, str] | None:
        if not filters.cuisines:
            return None
        names = _join_or(filters.cuisines)
        if not any(self._repository.resolve_cuisine(c) for c in filters.cuisines):  # IN-23
            message = f"No {names} restaurants found, so showing other cuisines."
        elif found == 0:
            message = f"No {names} places matched, so showing other cuisines."
        else:
            places = "place" if found == 1 else "places"
            message = f"Only {found} {names} {places} matched, so also showing other cuisines."
        return replace(filters, cuisines=()), message

    def _widen_location(self, filters: _Filters, found: int) -> tuple[_Filters, str] | None:
        if not self._repository.nearby_areas(filters.location):
            return None
        message = f"Also including places near {filters.location}."
        return replace(filters, include_nearby=True), message

    # ------------------------------------------------------------------ helpers

    def _query(self, filters: _Filters) -> pd.DataFrame:
        return self._repository.query(
            location=filters.location,
            budgets=filters.budgets,
            cuisines=filters.cuisines,
            min_rating=filters.min_rating,
            include_unrated=filters.include_unrated,
            include_nearby=filters.include_nearby,
        )

    def _rank_and_cap(self, matches: pd.DataFrame, stricter: pd.DataFrame) -> pd.DataFrame:
        """Top ``MAX_CANDIDATES`` by score (FILT-01, FILT-29).

        Matches that already passed the stricter filters (fewer than ``MIN_CANDIDATES`` of them)
        always keep a slot, so a widened search can't push the closest matches out (FILT-22).
        """
        limit = self._settings.max_candidates
        if len(matches) > limit:
            is_stricter = matches.index.isin(stricter.index)
            others = _ranked(matches[~is_stricter]).head(limit - int(is_stricter.sum()))
            matches = pd.concat([matches[is_stricter], others])
        return _ranked(matches)

    def _range(self, band: Budget) -> str:
        return display_range(band, self._settings.budget_low_max, self._settings.budget_medium_max)


def _ranked(rows: pd.DataFrame) -> pd.DataFrame:
    return rows.sort_values(_SORT_COLUMNS, ascending=_SORT_ASCENDING, kind="mergesort")


def _found(count: int) -> str:
    if count == 0:
        return "No matches"
    return "Only 1 match" if count == 1 else f"Only {count} matches"


def _join_or(names: Sequence[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return f"{', '.join(names[:-1])} or {names[-1]}"
