"""Bayesian weighted rating used for pre-ranking (architecture section 5.3).

    score = (v / (v + m)) * R + (m / (v + m)) * C

    R = restaurant rating, v = votes, m = vote threshold (RATING_VOTE_THRESHOLD),
    C = mean rating over *rated* restaurants (SCORE-05).

Unrated restaurants get ``UNRATED_FACTOR * C`` (SCORE-04), ranking them below an average rated
restaurant while keeping them eligible when the user opts in.

The pipeline computes ``score`` once at build time with :func:`compute_scores`; Phase 2 reuses
the same functions. Edge cases: SCORE-01 to SCORE-05.
"""

from __future__ import annotations

import math

import pandas as pd

UNRATED_FACTOR = 0.9


def mean_rating(ratings: pd.Series) -> float:
    """``C``: mean over non-null ratings only (SCORE-05). ``0.0`` if nothing is rated."""
    rated = pd.to_numeric(ratings, errors="coerce").dropna()
    return float(rated.mean()) if len(rated) else 0.0


def weighted_score(rating: float | None, votes: int, mean: float, vote_threshold: int) -> float:
    """Score for one restaurant. ``votes == 0`` gives exactly ``mean`` (SCORE-03)."""
    if rating is None or (isinstance(rating, float) and math.isnan(rating)):
        return UNRATED_FACTOR * mean
    v = max(int(votes), 0)
    m = vote_threshold
    return (v / (v + m)) * rating + (m / (v + m)) * mean


def compute_scores(
    ratings: pd.Series, votes: pd.Series, vote_threshold: int, mean: float | None = None
) -> pd.Series:
    """Vectorized :func:`weighted_score` over aligned ``ratings`` / ``votes`` columns."""
    r = pd.to_numeric(ratings, errors="coerce").astype("float64")
    v = pd.to_numeric(votes, errors="coerce").fillna(0).clip(lower=0).astype("float64")
    c = mean_rating(r) if mean is None else mean
    m = float(vote_threshold)
    rated_score = (v / (v + m)) * r + (m / (v + m)) * c
    return rated_score.where(r.notna(), UNRATED_FACTOR * c).astype("float64")
