"""Command-line interface (implementation plan, Phase 4).

    python -m zomato_reco Indiranagar medium --cuisine Italian --min-rating 4.0

Results go to stdout and logs to stderr. Exit codes: 0 for a result (including "no matches" and
the fallback), 1 for a setup or internal problem, 2 for input that can't be searched.

Edge cases: IN-02, IN-04, IN-06, IN-11, IN-34 (docs/edge-case.md).
"""

from __future__ import annotations

import argparse
import sys
import textwrap

from pydantic import ValidationError

from zomato_reco.config import Settings
from zomato_reco.core.budget import display_range
from zomato_reco.core.candidate_selector import InvalidPreferencesError
from zomato_reco.data.repository import RepositoryError
from zomato_reco.logging_config import configure_logging
from zomato_reco.models import Recommendation, RecommendationResult, UserPreferences
from zomato_reco.services.recommender import RecommendationError, create_service

FALLBACK_NOTICE = "AI explanations unavailable right now. Picks are ranked by rating."
NOT_AI_MARKER = "(not AI-explained)"
WIDTH = 88
INDENT = "   "

EXIT_OK, EXIT_FAILURE, EXIT_BAD_INPUT = 0, 1, 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m zomato_reco",
        description="Restaurant recommendations for neighbourhoods in Bangalore.",
    )
    parser.add_argument("location", help='neighbourhood, e.g. "Indiranagar"')
    parser.add_argument("budget", help="low, medium or high")
    parser.add_argument(
        "--cuisine",
        action="extend",
        nargs="+",
        default=[],
        metavar="NAME",
        help="one or more cuisines (any of them may match); repeatable",
    )
    parser.add_argument("--min-rating", type=float, metavar="N", help="minimum rating, 0 to 5")
    parser.add_argument(
        "--include-unrated", action="store_true", help="also consider new, unrated restaurants"
    )
    parser.add_argument(
        "--extra", default="", metavar="TEXT", help='other wishes, e.g. "family-friendly"'
    )
    return parser


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    _use_utf8()
    args = build_parser().parse_args(argv)
    try:
        settings = settings or Settings()
    except ValidationError as exc:  # CFG-02 to CFG-04
        return _fail(f"Invalid configuration:\n{_describe(exc)}", EXIT_FAILURE)
    configure_logging(settings.log_level)

    try:
        prefs = UserPreferences(
            location=args.location,
            budget=args.budget,
            cuisines=args.cuisine,
            min_rating=args.min_rating,
            include_unrated=args.include_unrated,
            extra_preferences=args.extra,
        )
    except ValidationError as exc:  # IN-05, IN-11, IN-34
        return _fail(f"Invalid preferences:\n{_describe(exc)}", EXIT_BAD_INPUT)

    try:
        service = create_service(settings)
        result = service.recommend(prefs)
    except InvalidPreferencesError as exc:  # IN-02, IN-04, IN-06
        return _fail(str(exc), EXIT_BAD_INPUT)
    except (RepositoryError, RecommendationError) as exc:
        return _fail(str(exc), EXIT_FAILURE)

    location = service.repository.resolve_location(prefs.location) or prefs.location
    print(format_result(result, location, prefs, settings))
    return EXIT_OK


def format_result(
    result: RecommendationResult, location: str, prefs: UserPreferences, settings: Settings
) -> str:
    """The result as plain text."""
    budget = display_range(prefs.budget, settings.budget_low_max, settings.budget_medium_max)
    blocks = [f"Restaurants in {location}, {prefs.budget.value} budget ({budget})"]
    if result.relaxations:
        blocks.append("\n".join(_wrap(f"Note: {message}", "") for message in result.relaxations))
    if result.recommendations:
        if result.source == "fallback":
            blocks.append(FALLBACK_NOTICE)
        if result.summary:
            blocks.append(_wrap(result.summary, ""))
        # In a fallback result the notice covers every card, so only topped-up cards are marked.
        mark = result.source == "llm"
        blocks.extend(
            _card(item, mark and not item.ai_explained) for item in result.recommendations
        )
    return "\n\n".join(blocks)


def _card(item: Recommendation, marked: bool) -> str:
    r = item.restaurant
    if r.is_unrated:
        rating = "New (no rating yet)"
    else:
        rating = f"⭐ {r.rating:.1f} ({r.votes:,} {'vote' if r.votes == 1 else 'votes'})"
    facts = [", ".join(r.cuisines) or "Cuisine not listed", rating]
    if r.cost_for_two is not None:
        facts.append(f"₹{r.cost_for_two:,} for two")
    explanation = item.explanation
    if marked:
        explanation += f" {NOT_AI_MARKER}"
    return "\n".join(
        [
            f"{item.rank}. {r.name}",
            _wrap(" · ".join(facts), INDENT),
            _wrap(r.address or r.location, INDENT),  # tells chain branches apart (UI-06)
            _wrap(explanation, INDENT),
        ]
    )


def _wrap(text: str, indent: str) -> str:
    # Non-printable characters are dropped so model or data text can't drive the terminal.
    printable = "".join(ch for ch in " ".join(text.split()) if ch.isprintable())
    return textwrap.fill(printable, width=WIDTH, initial_indent=indent, subsequent_indent=indent)


def _describe(error: ValidationError) -> str:
    return "\n".join(
        f"  {'.'.join(str(part) for part in item['loc']) or 'settings'}: {item['msg']}"
        for item in error.errors()
    )


def _fail(message: str, code: int) -> int:
    print(message, file=sys.stderr)
    return code


def _use_utf8() -> None:
    """The Windows console defaults to cp1252, which can't print ₹ or ⭐."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
