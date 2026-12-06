"""Deterministic ranking with template explanations when the LLM is unavailable.

Architecture section 5.8. Edge cases: FB-01 to FB-03 (docs/edge-case.md).
"""

from __future__ import annotations

from collections.abc import Sequence

from zomato_reco.models import Candidate, Recommendation, Restaurant

MAX_CUISINES_IN_TEMPLATE = 3


def template_explanation(restaurant: Restaurant) -> str:
    """A sentence built only from dataset facts; missing facts are left out (FB-02, FB-03)."""
    if restaurant.is_unrated:
        parts = ["New on Zomato (no rating yet)"]
    else:
        rating = f"Rated {restaurant.rating:.1f}"
        if restaurant.votes:
            diners = "diner" if restaurant.votes == 1 else "diners"
            rating += f" by {restaurant.votes:,} {diners}"
        parts = [rating]
    if restaurant.cuisines:
        parts.append(f"serves {_join_and(restaurant.cuisines[:MAX_CUISINES_IN_TEMPLATE])}")
    if restaurant.cost_for_two is not None:
        parts.append(f"about ₹{restaurant.cost_for_two:,} for two")
    return ", ".join(parts) + "."


def by_score(candidates: Sequence[Candidate]) -> list[Candidate]:
    """Highest score first; the sort is stable, so the selector's tie-breaks are kept."""
    return sorted(candidates, key=lambda c: -c.restaurant.score)


def template_recommendation(candidate: Candidate, rank: int) -> Recommendation:
    return Recommendation(
        rank=rank,
        restaurant=candidate.restaurant,
        explanation=template_explanation(candidate.restaurant),
        ai_explained=False,
    )


def rank(candidates: Sequence[Candidate], top_n: int) -> list[Recommendation]:
    """The top ``top_n`` candidates by score, explained from the data (FB-01)."""
    return [
        template_recommendation(candidate, position)
        for position, candidate in enumerate(by_score(candidates)[:top_n], start=1)
    ]


def _join_and(names: Sequence[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"
