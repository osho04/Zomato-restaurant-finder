"""Validate LLM output against the candidate set (architecture section 5.7).

The invariant: every returned restaurant comes from the candidate set, and its facts are copied
from the dataset. The LLM contributes only the order and the explanation text.

Edge cases: LLM-20 to LLM-31, VAL-01 to VAL-05 (docs/edge-case.md).
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from zomato_reco.core.fallback import by_score, template_explanation, template_recommendation
from zomato_reco.logging_config import add_request_fields, get_logger
from zomato_reco.models import Candidate, LLMResponse, Recommendation

log = get_logger(__name__)

MAX_EXPLANATION_CHARS = 400
MAX_SUMMARY_CHARS = 600
_SENTENCE_END = re.compile(r"[.!?](?=\s|$)")


class ValidationEmptyError(ValueError):
    """The LLM response contained no valid pick; the caller should use the fallback (VAL-02)."""


def normalize_ref(ref: str) -> str:
    """``" r3 "`` and ``"3"`` both become ``"R3"`` (LLM-21)."""
    text = ref.strip().upper()
    return f"R{text}" if text.isdecimal() else text


def validate(
    response: LLMResponse, candidates: Sequence[Candidate], top_n: int
) -> tuple[list[Recommendation], str | None]:
    """Return ``(recommendations, summary)``, ranked 1..k with ``k = min(top_n, candidates)``.

    Raises :class:`ValidationEmptyError` if no pick refers to a candidate.
    """
    by_ref = {c.ref: c for c in candidates}
    wanted = min(top_n, len(candidates))  # VAL-05

    chosen: dict[str, str] = {}  # ref -> explanation, in final order
    unknown = duplicates = 0
    # sorted() is stable, so equal or missing rank numbers keep the list order (LLM-26).
    for pick in sorted(response.recommendations, key=lambda p: p.rank):
        ref = normalize_ref(pick.ref)
        if ref not in by_ref:  # LLM-20, LLM-22, VAL-01
            unknown += 1
        elif ref in chosen:  # LLM-23
            duplicates += 1
        else:
            chosen[ref] = pick.explanation

    if not chosen:
        add_request_fields(unknown_refs=unknown)
        log.warning(
            "validation_empty",
            extra={"picks": len(response.recommendations), "unknown_refs": unknown},
        )
        raise ValidationEmptyError("The LLM response has no pick that refers to a candidate.")

    recommendations: list[Recommendation] = []
    templated = 0
    for ref, raw in list(chosen.items())[:wanted]:  # LLM-24
        restaurant = by_ref[ref].restaurant
        explanation = _shorten(raw, MAX_EXPLANATION_CHARS)
        ai_explained = bool(explanation)
        if not explanation:  # LLM-27
            explanation = template_explanation(restaurant)
            templated += 1
        recommendations.append(
            Recommendation(
                rank=len(recommendations) + 1,
                restaurant=restaurant,
                explanation=explanation,
                ai_explained=ai_explained,
            )
        )

    topped_up = 0
    for candidate in by_score(candidates):  # LLM-25, VAL-04
        if len(recommendations) >= wanted:
            break
        if candidate.ref not in chosen:
            recommendations.append(template_recommendation(candidate, len(recommendations) + 1))
            topped_up += 1

    adjustments = {
        "unknown_refs": unknown,
        "duplicate_refs": duplicates,
        "empty_explanations": templated,
        "topped_up": topped_up,
    }
    add_request_fields(**adjustments)
    if any(adjustments.values()):
        log.info("validation_adjusted", extra=adjustments)
    summary = _shorten(response.summary or "", MAX_SUMMARY_CHARS) or None  # LLM-31
    return recommendations, summary


def _shorten(text: str, limit: int) -> str:
    """Collapse whitespace and cut long text at a sentence boundary, else a word (LLM-28)."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    head = text[: limit + 1]
    ends = [m.end() for m in _SENTENCE_END.finditer(head) if m.end() <= limit]
    if ends:
        return head[: ends[-1]]
    return head[: head.rfind(" ") if " " in head else limit - 1].rstrip(",;:") + "…"
