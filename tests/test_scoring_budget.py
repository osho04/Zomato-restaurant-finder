"""Unit tests for core/scoring.py (SCORE-01..05) and core/budget.py (DATA-12, DATA-15)."""

from __future__ import annotations

import pandas as pd
import pytest

from zomato_reco.core.budget import adjacent_bands, band_for_cost, cost_range, display_range
from zomato_reco.core.scoring import UNRATED_FACTOR, compute_scores, mean_rating, weighted_score
from zomato_reco.models import Budget

# --------------------------------------------------------------------------- scoring


def test_mean_rating_ignores_unrated() -> None:  # SCORE-05
    assert mean_rating(pd.Series([4.0, None, 3.0, float("nan")])) == pytest.approx(3.5)
    assert mean_rating(pd.Series([], dtype="float64")) == 0.0


def test_many_votes_score_close_to_rating() -> None:  # SCORE-01
    assert weighted_score(4.3, 10_000, mean=3.6, vote_threshold=50) == pytest.approx(4.3, abs=0.01)


def test_few_votes_pulled_toward_mean() -> None:  # SCORE-02
    few = weighted_score(4.9, 3, mean=3.6, vote_threshold=50)
    many = weighted_score(4.3, 800, mean=3.6, vote_threshold=50)
    assert few < many
    assert 3.6 < few < 4.9


def test_zero_votes_gives_mean() -> None:  # SCORE-03
    assert weighted_score(4.9, 0, mean=3.6, vote_threshold=50) == pytest.approx(3.6)


def test_unrated_score() -> None:  # SCORE-04
    assert weighted_score(None, 0, mean=3.6, vote_threshold=50) == pytest.approx(0.9 * 3.6)
    assert UNRATED_FACTOR == 0.9


def test_compute_scores_matches_scalar() -> None:
    ratings = pd.Series([4.9, 4.3, None, 4.0])
    votes = pd.Series([3, 800, 0, 0])
    scores = compute_scores(ratings, votes, vote_threshold=50)
    c = mean_rating(ratings)
    expected = [
        weighted_score(r if pd.notna(r) else None, v, c, 50)
        for r, v in zip(ratings, votes, strict=True)
    ]
    assert scores.tolist() == pytest.approx(expected)


# --------------------------------------------------------------------------- budget


@pytest.mark.parametrize(
    ("cost", "expected"),
    [
        (40, Budget.LOW),
        (300, Budget.LOW),  # DATA-15: inclusive upper bound
        (301, Budget.MEDIUM),
        (600, Budget.MEDIUM),
        (601, Budget.HIGH),
        (6000, Budget.HIGH),
        (None, None),  # DATA-12
        (float("nan"), None),
        (0, None),
    ],
)
def test_band_for_cost(cost, expected) -> None:
    assert band_for_cost(cost, low_max=300, medium_max=600) == expected


def test_cost_range_covers_bands_without_gaps() -> None:
    assert cost_range(Budget.LOW, 300, 600) == (1, 300)
    assert cost_range(Budget.MEDIUM, 300, 600) == (301, 600)
    assert cost_range(Budget.HIGH, 300, 600) == (601, None)


@pytest.mark.parametrize(
    ("budget", "expected"),
    [
        (Budget.LOW, "up to ₹300 for two"),
        (Budget.MEDIUM, "₹301–600 for two"),
        (Budget.HIGH, "over ₹600 for two"),
    ],
)
def test_display_range(budget, expected) -> None:
    assert display_range(budget, 300, 600) == expected


def test_display_range_uses_thousands_separator() -> None:
    assert display_range(Budget.MEDIUM, 1000, 2500) == "₹1,001–2,500 for two"


@pytest.mark.parametrize(
    ("budget", "expected"),
    [
        (Budget.LOW, (Budget.MEDIUM,)),
        (Budget.MEDIUM, (Budget.LOW, Budget.HIGH)),
        (Budget.HIGH, (Budget.MEDIUM,)),
    ],
)
def test_FILT_21_adjacent_bands(budget, expected) -> None:
    assert adjacent_bands(budget) == expected
