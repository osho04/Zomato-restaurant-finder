"""Deterministic LLMClient stub for tests and offline development (LLM_PROVIDER=fake).

It reads the candidates back out of the prompt and returns the first ``top_n``. The selector
lists candidates in score order, so these are the highest-scoring ones.
"""

from __future__ import annotations

import json
import re

from zomato_reco.llm.base import LLMUnavailableError
from zomato_reco.models import LLMPick, LLMResponse

_CANDIDATES = re.compile(r"<candidates>\n(.*?)\n</candidates>", re.DOTALL)
FAKE_SUMMARY = "Offline demo mode: picks follow the rating score, not an AI ranking."


class FakeLLMClient:
    def __init__(self, top_n: int = 5) -> None:
        self._top_n = top_n

    def rank(self, system: str, user: str) -> LLMResponse:
        match = _CANDIDATES.search(user)
        if match is None:
            raise LLMUnavailableError("The prompt has no <candidates> block.")
        picks = [
            LLMPick(ref=item["ref"], rank=rank, explanation=_explain(item))
            for rank, item in enumerate(json.loads(match.group(1))[: self._top_n], start=1)
        ]
        return LLMResponse(recommendations=picks, summary=FAKE_SUMMARY)


def _explain(item: dict) -> str:
    cuisines = ", ".join(item.get("cuisines", [])) or "a mixed menu"
    rating = "no rating yet" if item.get("rating") is None else f"rated {item['rating']}"
    return f"{item['name']} serves {cuisines} in {item['location']} and is {rating}."
