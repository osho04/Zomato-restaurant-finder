"""Domain model validation. IDs refer to docs/edge-case.md."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from zomato_reco.models import (
    Budget,
    Candidate,
    LLMResponse,
    Recommendation,
    RecommendationResult,
    Restaurant,
    UserPreferences,
)


def make_restaurant(**overrides: object) -> Restaurant:
    data = {
        "id": "abc123def456",
        "name": "Jalsa",
        "address": "942, 21st Main Road, Banashankari, Bangalore",
        "location": "Banashankari",
        "areas": ["Banashankari", "Jayanagar"],
        "cuisines": ["North Indian", "Mughlai", "Chinese"],
        "rating": 4.1,
        "votes": 775,
        "cost_for_two": 800,
        "budget_band": "medium",
    }
    data.update(overrides)
    return Restaurant(**data)


# ---------------------------------------------------------------- UserPreferences


def test_valid_preferences() -> None:
    prefs = UserPreferences(location="Indiranagar", budget="medium", cuisines=["Italian"])
    assert prefs.budget is Budget.MEDIUM
    assert prefs.min_rating is None
    assert prefs.include_unrated is False
    assert prefs.extra_preferences == ""


@pytest.mark.parametrize("location", ["", "   "])
def test_IN_05_blank_location_is_rejected(location: str) -> None:
    with pytest.raises(ValidationError, match="location"):
        UserPreferences(location=location, budget="low")


def test_location_whitespace_is_stripped() -> None:
    assert UserPreferences(location="  BTM ", budget="low").location == "BTM"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("low", Budget.LOW), ("Medium", Budget.MEDIUM), (" HIGH ", Budget.HIGH)],
)
def test_IN_10_budget_any_case(raw: str, expected: Budget) -> None:
    assert UserPreferences(location="BTM", budget=raw).budget is expected


@pytest.mark.parametrize("raw", ["cheap", "500", ""])
def test_IN_11_invalid_budget_lists_allowed_values(raw: str) -> None:
    with pytest.raises(ValidationError) as exc:
        UserPreferences(location="BTM", budget=raw)
    assert "low" in str(exc.value) and "high" in str(exc.value)


@pytest.mark.parametrize("rating", [6, 5.01, -1, -0.1, math.nan, math.inf])
def test_IN_34_min_rating_out_of_range_is_rejected(rating: float) -> None:
    with pytest.raises(ValidationError, match="min_rating"):
        UserPreferences(location="BTM", budget="low", min_rating=rating)


@pytest.mark.parametrize("rating", [0.0, 4.0, 5.0])
def test_min_rating_boundaries_are_accepted(rating: float) -> None:
    assert UserPreferences(location="BTM", budget="low", min_rating=rating).min_rating == rating


def test_blank_cuisines_are_dropped() -> None:
    prefs = UserPreferences(location="BTM", budget="low", cuisines=[" Italian ", "", "  "])
    assert prefs.cuisines == ["Italian"]


# ---------------------------------------------------------------- Restaurant / Candidate


def test_unrated_restaurant() -> None:
    restaurant = make_restaurant(rating=None)
    assert restaurant.is_unrated
    assert not make_restaurant().is_unrated


@pytest.mark.parametrize("rating", [5.5, -0.5])
def test_restaurant_rating_out_of_range_is_rejected(rating: float) -> None:
    with pytest.raises(ValidationError):
        make_restaurant(rating=rating)


@pytest.mark.parametrize("ref", ["R1", "R7", "R20"])
def test_candidate_valid_refs(ref: str) -> None:
    assert Candidate(ref=ref, restaurant=make_restaurant()).ref == ref


@pytest.mark.parametrize("ref", ["r1", "R0", "R", "1", "R01", " R1"])
def test_candidate_invalid_refs(ref: str) -> None:
    with pytest.raises(ValidationError):
        Candidate(ref=ref, restaurant=make_restaurant())


# ---------------------------------------------------------------- LLM + result models


def test_llm_response_parses_and_has_json_schema() -> None:
    response = LLMResponse.model_validate(
        {"recommendations": [{"ref": "R1", "rank": 1, "explanation": "Fits your budget."}]}
    )
    assert response.summary is None
    schema = LLMResponse.model_json_schema()
    assert "recommendations" in schema["properties"]


def test_recommendation_result_defaults() -> None:
    result = RecommendationResult(
        source="llm",
        recommendations=[
            Recommendation(rank=1, restaurant=make_restaurant(), explanation="Great fit.")
        ],
    )
    assert result.recommendations[0].ai_explained is True
    assert result.relaxations == []
    assert result.latency_ms == 0


def test_recommendation_result_rejects_unknown_source() -> None:
    with pytest.raises(ValidationError):
        RecommendationResult(source="cache")
