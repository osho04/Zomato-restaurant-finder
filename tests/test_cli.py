"""Command-line interface, offline. IDs refer to docs/edge-case.md."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from factories import make_row
from zomato_reco.__main__ import FALLBACK_NOTICE, NOT_AI_MARKER, format_result, main
from zomato_reco.ingestion import pipeline
from zomato_reco.models import Recommendation, RecommendationResult, Restaurant, UserPreferences

FIXTURE = Path(__file__).parent / "fixtures" / "sample_zomato.csv"


@pytest.fixture(autouse=True)
def restore_logger():
    """``main`` configures the package logger; undo it so other tests aren't affected."""
    logger = logging.getLogger("zomato_reco")
    handlers, level, propagate = list(logger.handlers), logger.level, logger.propagate
    logger.handlers = []
    yield
    logger.handlers, logger.propagate = handlers, propagate
    logger.setLevel(level)


@pytest.fixture
def run(make_settings, tmp_path, capsys):
    """``run(*argv, **settings)`` against the fixture data; returns (exit code, stdout, stderr)."""
    path = tmp_path / "restaurants.parquet"
    pipeline.run_pipeline(make_settings(), csv_path=FIXTURE, output_path=path)

    def _run(*argv: str, **overrides: object):
        overrides.setdefault("llm_provider", "fake")
        overrides.setdefault("data_path", path)
        capsys.readouterr()
        code = main(list(argv), settings=make_settings(**overrides))
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    return _run


def test_prints_ranked_recommendations(run) -> None:
    code, out, err = run("banashankari", "HIGH", "--cuisine", "North Indian")
    assert code == 0
    assert "Restaurants in Banashankari, high budget (over ₹600 for two)" in out
    assert "1. " in out and "Jalsa" in out and "for two" in out
    assert FALLBACK_NOTICE not in out
    assert "msg=recommendation_request" in err and "msg=" not in out


def test_all_options_are_accepted(run) -> None:
    code, out, _ = run(
        "Indiranagar",
        "medium",
        "--cuisine",
        "Italian",
        "Cafe",
        "--cuisine",
        "Chinese",
        "--min-rating",
        "4.0",
        "--include-unrated",
        "--extra",
        "family-friendly",
    )
    assert code == 0
    assert "Restaurants in Indiranagar" in out


def test_missing_api_key_shows_the_fallback_notice(run) -> None:  # LLM-01
    code, out, err = run("Banashankari", "high", llm_provider="groq")
    assert code == 0
    assert FALLBACK_NOTICE in out
    assert NOT_AI_MARKER not in out
    assert "llm_api_key_missing" in err


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (("Delhi", "low"), "We only cover Bangalore neighbourhoods"),  # IN-02
        (("Indranagar", "low"), "Did you mean Indiranagar?"),  # IN-04
        (("Bengaluru", "low"), "Pick a neighbourhood"),  # IN-06
        (("Indiranagar", "cheap"), "budget"),  # IN-11
        (("Indiranagar", "low", "--min-rating", "6"), "min_rating"),  # IN-34
        (("  ", "low"), "location"),  # IN-05
    ],
)
def test_bad_input_exits_2_without_a_traceback(run, argv, expected) -> None:
    code, out, err = run(*argv)
    assert code == 2
    assert expected in err
    assert "Traceback" not in err and out == ""


def test_missing_data_exits_1_with_build_hint(run, tmp_path) -> None:
    code, _, err = run("Indiranagar", "low", data_path=tmp_path / "absent.parquet")
    assert code == 1
    assert "scripts/build_data.py" in err


def test_format_marks_topped_up_and_unrated_cards(make_settings) -> None:
    restaurant = Restaurant.model_validate(make_row("Fresh", rating=None, votes=0))
    rated = Restaurant.model_validate(make_row("Old", votes=1))
    result = RecommendationResult(
        recommendations=[
            Recommendation(rank=1, restaurant=restaurant, explanation="From the \x1b[31mAI."),
            Recommendation(rank=2, restaurant=rated, explanation="Template.", ai_explained=False),
        ],
        relaxations=["Also including places near Indiranagar."],
        source="llm",
    )
    prefs = UserPreferences(location="Indiranagar", budget="low")
    text = format_result(result, "Indiranagar", prefs, make_settings())
    assert "Note: Also including places near Indiranagar." in text
    assert "New (no rating yet)" in text and "(1 vote)" in text
    assert text.count(NOT_AI_MARKER) == 1
    assert "Fresh Street" in text
    assert "\x1b" not in text


def test_format_empty_result_shows_only_the_explanation(make_settings) -> None:
    result = RecommendationResult(relaxations=["No restaurants match."], source="fallback")
    prefs = UserPreferences(location="Indiranagar", budget="low")
    text = format_result(result, "Indiranagar", prefs, make_settings())
    assert "No restaurants match." in text
    assert FALLBACK_NOTICE not in text
