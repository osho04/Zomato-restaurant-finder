"""Validator and fallback ranker. IDs refer to docs/edge-case.md."""

from __future__ import annotations

import pytest

from factories import make_candidate, make_candidates
from zomato_reco.core import fallback
from zomato_reco.core.validator import (
    MAX_EXPLANATION_CHARS,
    ValidationEmptyError,
    normalize_ref,
    validate,
)
from zomato_reco.models import LLMPick, LLMResponse


def response(*picks: tuple, summary: str | None = None) -> LLMResponse:
    """Picks are ``(ref, rank)`` or ``(ref, rank, explanation)``."""
    return LLMResponse(
        recommendations=[
            LLMPick(ref=p[0], rank=p[1], explanation=p[2] if len(p) > 2 else f"why {p[0]}")
            for p in picks
        ],
        summary=summary,
    )


def refs(recommendations) -> list[str]:
    return [r.restaurant.name for r in recommendations]


def test_valid_response_keeps_llm_order_and_dataset_facts() -> None:
    candidates = make_candidates(3)
    recs, summary = validate(
        response(("R3", 1), ("R1", 2), ("R2", 3), summary="Nice."), candidates, 3
    )
    assert refs(recs) == ["R3", "R1", "R2"]
    assert [r.rank for r in recs] == [1, 2, 3]
    assert all(r.ai_explained for r in recs)
    assert recs[0].restaurant is candidates[2].restaurant  # VAL-03
    assert recs[0].explanation == "why R3"
    assert summary == "Nice."


@pytest.mark.parametrize("bad", ["R25", "Toscana", "", "R0"])
def test_LLM_20_22_unknown_refs_are_dropped(bad) -> None:
    recs, _ = validate(response((bad, 1), ("R2", 2)), make_candidates(3), 1)
    assert refs(recs) == ["R2"]
    assert recs[0].rank == 1


@pytest.mark.parametrize("raw", ["r3", " R3 ", "3"])
def test_LLM_21_ref_formats_are_normalized(raw) -> None:
    assert normalize_ref(raw) == "R3"


def test_LLM_23_duplicate_refs_keep_the_first() -> None:
    recs, _ = validate(response(("R1", 1, "first"), ("r1", 2, "second")), make_candidates(1), 5)
    assert [r.explanation for r in recs] == ["first"]


def test_LLM_24_extra_picks_are_truncated_in_rank_order() -> None:
    recs, _ = validate(response(("R1", 3), ("R2", 1), ("R3", 2)), make_candidates(3), 2)
    assert refs(recs) == ["R2", "R3"]


def test_LLM_25_VAL_04_too_few_picks_are_topped_up_by_score() -> None:
    recs, _ = validate(response(("R3", 1)), make_candidates(6), 4)
    assert refs(recs) == ["R3", "R1", "R2", "R4"]
    assert [r.rank for r in recs] == [1, 2, 3, 4]
    assert [r.ai_explained for r in recs] == [True, False, False, False]
    assert recs[1].explanation == fallback.template_explanation(recs[1].restaurant)


@pytest.mark.parametrize(
    ("ranks", "expected"),
    [((0, 0, 0), ["R1", "R2", "R3"]), ((7, 2, 2), ["R2", "R3", "R1"])],
)
def test_LLM_26_odd_rank_numbers_are_renumbered(ranks, expected) -> None:
    picks = [(f"R{i}", rank) for i, rank in enumerate(ranks, start=1)]
    recs, _ = validate(response(*picks), make_candidates(3), 3)
    assert refs(recs) == expected
    assert [r.rank for r in recs] == [1, 2, 3]


@pytest.mark.parametrize("empty", ["", "  \n "])
def test_LLM_27_empty_explanation_uses_the_template(empty) -> None:
    recs, _ = validate(response(("R1", 1, empty)), make_candidates(1), 5)
    assert recs[0].explanation.startswith("Rated 4.0")
    assert recs[0].ai_explained is False


def test_LLM_28_long_explanation_is_cut_at_a_sentence() -> None:
    text = "This is a sentence about food. " * 40
    recs, _ = validate(response(("R1", 1, text)), make_candidates(1), 5)
    assert len(recs[0].explanation) <= MAX_EXPLANATION_CHARS
    assert recs[0].explanation.endswith("food.")


def test_LLM_28_long_text_without_sentences_is_cut_at_a_word() -> None:
    recs, _ = validate(response(("R1", 1, "tasty " * 200)), make_candidates(1), 5)
    assert len(recs[0].explanation) <= MAX_EXPLANATION_CHARS
    assert recs[0].explanation.endswith("tasty…")


@pytest.mark.parametrize("summary", [None, "", "   "])
def test_LLM_31_blank_summary_is_none(summary) -> None:
    assert validate(response(("R1", 1), summary=summary), make_candidates(1), 5)[1] is None


@pytest.mark.parametrize("picks", [(), (("R9", 1), ("Truffles", 2))])
def test_VAL_02_no_valid_pick_raises(picks) -> None:
    with pytest.raises(ValidationEmptyError):
        validate(response(*picks), make_candidates(3), 5)


def test_VAL_05_result_size_is_limited_by_candidates() -> None:
    recs, _ = validate(response(("R1", 1)), make_candidates(2), 5)
    assert refs(recs) == ["R1", "R2"]


def test_FB_01_fallback_takes_the_top_by_score() -> None:
    candidates = list(reversed(make_candidates(7)))
    recs = fallback.rank(candidates, 5)
    assert refs(recs) == ["R1", "R2", "R3", "R4", "R5"]
    assert [r.rank for r in recs] == [1, 2, 3, 4, 5]
    assert not any(r.ai_explained for r in recs)


def test_FB_01_template_uses_dataset_facts() -> None:
    restaurant = make_candidate(
        "R1", rating=4.3, votes=812, cuisines=["Italian", "Pizza"], cost_for_two=1700
    ).restaurant
    assert fallback.template_explanation(restaurant) == (
        "Rated 4.3 by 812 diners, serves Italian and Pizza, about ₹1,700 for two."
    )


def test_FB_02_unrated_never_says_none() -> None:
    restaurant = make_candidate(
        "R1", rating=None, votes=0, cuisines=["North Indian"], cost_for_two=600
    ).restaurant
    assert fallback.template_explanation(restaurant) == (
        "New on Zomato (no rating yet), serves North Indian, about ₹600 for two."
    )


def test_FB_03_missing_fields_leave_no_dangling_text() -> None:
    restaurant = make_candidate("R1", cuisines=[], cost_for_two=None, votes=0).restaurant
    assert fallback.template_explanation(restaurant) == "Rated 4.0."
