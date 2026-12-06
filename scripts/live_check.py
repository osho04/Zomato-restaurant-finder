"""Phase 3d live check: one real Groq request per effort level on real candidates.

Needs GROQ_API_KEY (in .env or the environment) and the built dataset. Run:

    python scripts/live_check.py                 # effort medium, then low
    python scripts/live_check.py --effort low    # one level only

It prints the validated picks, how many refs the model got wrong, latency and token usage.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time

from zomato_reco.config import Settings
from zomato_reco.core.candidate_selector import CandidateSelector
from zomato_reco.core.prompt_builder import PROMPT_VERSION, PromptBuilder
from zomato_reco.core.validator import ValidationEmptyError, normalize_ref, validate
from zomato_reco.data.repository import RepositoryError, RestaurantRepository
from zomato_reco.llm import GroqClient, LLMError
from zomato_reco.logging_config import configure_logging
from zomato_reco.models import UserPreferences

PREFERENCES = UserPreferences(
    location="Indiranagar",
    budget="medium",
    cuisines=["Italian", "Continental"],
    min_rating=4.0,
    extra_preferences="family-friendly, not too loud",
)


class _LastCall(logging.Handler):
    """Keeps the client's most recent ``llm_call`` log record, which carries token usage."""

    record: logging.LogRecord | None = None

    def emit(self, record: logging.LogRecord) -> None:
        if record.getMessage() == "llm_call":
            self.record = record


def run(effort: str, repository: RestaurantRepository, settings: Settings) -> bool:
    settings = settings.model_copy(update={"llm_effort": effort})
    selection = CandidateSelector(repository, settings).select(PREFERENCES)
    system, user = PromptBuilder(settings).build(PREFERENCES, selection)
    last = _LastCall()
    logging.getLogger("zomato_reco").addHandler(last)
    print(f"\n=== effort={effort} model={settings.llm_model} prompt_version={PROMPT_VERSION}")
    print(f"candidates={len(selection.candidates)} prompt_chars={len(system) + len(user)}")
    started = time.perf_counter()
    try:
        response = GroqClient(settings).rank(system, user)
        recommendations, summary = validate(response, selection.candidates, settings.top_n)
    except (LLMError, ValidationEmptyError) as exc:
        print(f"FAILED: {type(exc).__name__}: {exc}")
        return False
    finally:
        logging.getLogger("zomato_reco").removeHandler(last)
    elapsed = time.perf_counter() - started

    refs = {c.ref for c in selection.candidates}
    invalid = [p.ref for p in response.recommendations if normalize_ref(p.ref) not in refs]
    print(f"latency={elapsed:.2f}s invalid_refs={invalid or 'none'}")
    if last.record is not None:
        print(f"tokens_in={last.record.tokens_in} tokens_out={last.record.tokens_out}")
    if summary:
        print(f"summary: {summary}")
    for item in recommendations:
        marker = "" if item.ai_explained else " (not AI-explained)"
        print(f"{item.rank}. {item.restaurant.name}{marker}\n   {item.explanation}")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--effort", choices=["low", "medium", "high"], action="append")
    parser.add_argument(
        "--pause", type=float, default=60.0, help="seconds between runs, for per-minute limits"
    )
    args = parser.parse_args(argv)

    sys.stdout.reconfigure(encoding="utf-8")  # the Windows console defaults to cp1252
    settings = Settings()
    configure_logging(settings.log_level)
    if not settings.has_api_key:
        print("GROQ_API_KEY is not set. Add it to .env, then run this again.", file=sys.stderr)
        return 1
    try:
        repository = RestaurantRepository.load(settings=settings)
    except RepositoryError as exc:
        print(exc, file=sys.stderr)
        return 1

    passed = True
    for index, effort in enumerate(args.effort or ["medium", "low"]):
        if index:
            time.sleep(args.pause)
        passed = run(effort, repository, settings) and passed
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
