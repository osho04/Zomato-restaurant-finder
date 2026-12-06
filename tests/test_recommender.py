"""RecommendationService integration tests, offline. IDs refer to docs/edge-case.md."""

from __future__ import annotations

import logging
import time

import groq
import httpx
import pytest

from factories import make_frame, make_row, many
from zomato_reco.core.candidate_selector import NO_MATCH_MESSAGE, InvalidPreferencesError
from zomato_reco.data.repository import RestaurantRepository
from zomato_reco.llm import (
    FakeLLMClient,
    GroqClient,
    LLMConfigError,
    LLMRefusalError,
    LLMUnavailableError,
)
from zomato_reco.logging_config import KeyValueFormatter
from zomato_reco.models import LLMPick, LLMResponse, UserPreferences
from zomato_reco.services.recommender import (
    RecommendationError,
    create_service,
    preferences_hash,
)

PREFS = UserPreferences(location="Indiranagar", budget="low")
ROWS = [make_row(f"Place{i}", rating=4.9 - i / 10) for i in range(1, 9)]


class StubLLM:
    """Returns ``response``, or raises it if it is an exception. Counts calls."""

    def __init__(self, response: LLMResponse | Exception, delay: float = 0.0) -> None:
        self.response = response
        self.delay = delay
        self.calls = 0

    def rank(self, system: str, user: str) -> LLMResponse:
        self.calls += 1
        time.sleep(self.delay)
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def picks(*refs: str) -> LLMResponse:
    return LLMResponse(
        recommendations=[
            LLMPick(ref=ref, rank=i, explanation=f"Why {ref}.") for i, ref in enumerate(refs, 1)
        ],
        summary="A summary.",
    )


@pytest.fixture
def logs(caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(logging.getLogger("zomato_reco"), "propagate", True)
    caplog.set_level(logging.DEBUG, logger="zomato_reco")
    return caplog


@pytest.fixture
def make_service(make_settings):
    def _make(llm=None, rows=ROWS, **overrides: object):
        settings = make_settings(llm_provider="fake", **overrides)
        return create_service(settings, RestaurantRepository(make_frame(*rows)), llm)

    return _make


def request_records(logs) -> list[logging.LogRecord]:
    return [r for r in logs.records if r.getMessage() == "recommendation_request"]


# --------------------------------------------------------------------------- happy path


def test_happy_path_with_fake_client(make_service) -> None:
    service = make_service()  # the factory picks the client from LLM_PROVIDER=fake
    assert isinstance(service._llm, FakeLLMClient)
    result = service.recommend(PREFS)
    assert result.source == "llm"
    assert [r.rank for r in result.recommendations] == [1, 2, 3, 4, 5]
    assert [r.restaurant.name for r in result.recommendations] == [f"Place{i}" for i in range(1, 6)]
    assert all(r.ai_explained and r.explanation for r in result.recommendations)
    assert result.summary
    assert result.relaxations == []


def test_llm_order_and_explanations_are_used(make_service) -> None:
    result = make_service(StubLLM(picks("R3", "R1"))).recommend(PREFS)
    assert [r.restaurant.name for r in result.recommendations[:2]] == ["Place3", "Place1"]
    assert result.recommendations[0].explanation == "Why R3."
    assert [r.ai_explained for r in result.recommendations] == [True, True, False, False, False]
    assert result.summary == "A summary."


def test_relaxations_are_passed_through(make_service) -> None:
    prefs = UserPreferences(location="Indiranagar", budget="low", min_rating=4.9)
    result = make_service().recommend(prefs)
    assert result.relaxations == ["No matches at 4.9+. Showing 4.4+."]
    assert result.source == "llm"


# --------------------------------------------------------------------------- fallback


@pytest.mark.parametrize(
    "error",
    [LLMUnavailableError("down"), LLMConfigError("no key"), LLMRefusalError("no")],
    ids=lambda e: type(e).__name__,
)
def test_llm_errors_give_the_fallback(make_service, error) -> None:
    llm = StubLLM(error)
    result = make_service(llm).recommend(PREFS)
    assert llm.calls == 1
    assert result.source == "fallback"
    assert result.summary is None
    assert [r.restaurant.name for r in result.recommendations] == [f"Place{i}" for i in range(1, 6)]
    assert not any(r.ai_explained for r in result.recommendations)
    assert result.recommendations[0].explanation.startswith("Rated 4.8")


@pytest.mark.parametrize("response", [picks("R99", "Place1"), picks()], ids=["invalid", "empty"])
def test_VAL_02_no_valid_pick_gives_the_fallback(make_service, response) -> None:
    result = make_service(StubLLM(response)).recommend(PREFS)
    assert result.source == "fallback"
    assert result.summary is None
    assert len(result.recommendations) == 5


def test_LLM_01_missing_api_key_gives_the_fallback(make_settings) -> None:
    settings = make_settings()  # LLM_PROVIDER=groq, no key
    result = create_service(settings, RestaurantRepository(make_frame(*ROWS))).recommend(PREFS)
    assert result.source == "fallback"
    assert len(result.recommendations) == 5


def test_LLM_10_unexpected_error_gives_the_fallback_and_logs_traceback(make_service, logs) -> None:
    result = make_service(StubLLM(RuntimeError("sdk bug"))).recommend(PREFS)
    assert result.source == "fallback"
    [record] = [r for r in logs.records if r.getMessage() == "llm_unexpected_error"]
    assert record.levelno == logging.ERROR
    assert record.exc_info is not None


def test_FB_04_failing_fallback_raises_a_friendly_error(make_service, logs) -> None:
    service = make_service(StubLLM(LLMUnavailableError("down")))

    def broken(candidates, top_n):
        raise KeyError("bug")

    service._rank_fallback = broken
    with pytest.raises(RecommendationError, match="Something went wrong"):
        service.recommend(PREFS)
    assert "fallback_failed" in logs.messages


# --------------------------------------------------------------------------- empty and invalid


def test_SVC_01_no_candidates_means_no_llm_call(make_service) -> None:  # FILT-27
    llm = StubLLM(picks("R1"))
    result = make_service(llm, rows=[make_row("Posh", cost_for_two=None)]).recommend(PREFS)
    assert llm.calls == 0
    assert result.recommendations == []
    assert result.summary is None
    assert result.relaxations[-1] == NO_MATCH_MESSAGE
    assert result.source == "fallback"


def test_FILT_28_fewer_candidates_than_top_n(make_service) -> None:
    result = make_service(rows=many("Few", 2)).recommend(PREFS)
    assert len(result.recommendations) == 2


def test_invalid_preferences_reach_the_caller(make_service) -> None:
    llm = StubLLM(picks("R1"))
    with pytest.raises(InvalidPreferencesError):
        make_service(llm).recommend(UserPreferences(location="Delhi", budget="low"))
    assert llm.calls == 0


# --------------------------------------------------------------------------- latency and logs


def test_SVC_02_latency_covers_the_fallback_path(make_service) -> None:
    result = make_service(StubLLM(LLMUnavailableError("slow"), delay=0.05)).recommend(PREFS)
    assert result.latency_ms >= 40


def test_one_summary_line_per_request(make_service, logs) -> None:
    service = make_service(StubLLM(picks("R1", "R1", "R42")))
    service.recommend(PREFS)
    service.recommend(PREFS)
    first, second = request_records(logs)
    assert first.request_id != second.request_id
    assert first.prefs_hash == second.prefs_hash == preferences_hash(PREFS)
    assert (first.candidates, first.relaxations, first.results) == (8, 0, 5)
    assert first.source == "llm"
    assert (first.provider, first.model, first.prompt_version) == ("fake", "fake", "1")
    assert (first.unknown_refs, first.duplicate_refs, first.topped_up) == (1, 1, 4)
    assert first.llm_ms >= 0 and first.latency_ms >= 0


def test_summary_line_records_the_fallback_reason(make_service, logs) -> None:
    make_service(StubLLM(LLMRefusalError("no"))).recommend(PREFS)
    [record] = request_records(logs)
    assert (record.source, record.fallback_reason) == ("fallback", "LLMRefusalError")


def test_OPS_03_summary_line_carries_token_usage(make_settings, logs) -> None:
    body = {
        "id": "x",
        "object": "chat.completion",
        "created": 0,
        "model": "m",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": picks("R1").model_dump_json()},
            }
        ],
        "usage": {"prompt_tokens": 2500, "completion_tokens": 600, "total_tokens": 3100},
    }
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    settings = make_settings(groq_api_key="gsk_test-secret")
    sdk = groq.Groq(
        api_key="gsk_test-secret", max_retries=0, http_client=httpx.Client(transport=transport)
    )
    repository = RestaurantRepository(make_frame(*ROWS))
    create_service(settings, repository, GroqClient(settings, client=sdk)).recommend(PREFS)
    [record] = request_records(logs)
    assert (record.tokens_in, record.tokens_out) == (2500, 600)
    assert record.model == "openai/gpt-oss-120b"
    formatted = "\n".join(KeyValueFormatter().format(r) for r in logs.records)
    assert "gsk_test-secret" not in formatted  # OPS-01


def test_FREE_11_free_text_is_never_logged(make_service, logs) -> None:
    secret = "I'm Rahul, phone 9876543210"
    prefs = UserPreferences(location="Indiranagar", budget="low", extra_preferences=secret)
    make_service().recommend(prefs)
    assert request_records(logs)
    formatted = "\n".join(KeyValueFormatter().format(r) for r in logs.records)
    assert "Rahul" not in formatted and "9876543210" not in formatted


def test_every_line_in_a_request_shares_its_id(make_service) -> None:
    lines: list[str] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            lines.append(KeyValueFormatter().format(record))

    logger = logging.getLogger("zomato_reco")
    handler, level = Capture(), logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        make_service(StubLLM(LLMUnavailableError("down"))).recommend(PREFS)
        logger.info("afterwards")
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)
    *during, after = lines
    ids = {line.split("request_id=")[1].split()[0] for line in during}
    assert len(during) >= 2 and len(ids) == 1
    assert all(line.count("request_id=") == 1 for line in during)
    assert "request_id=" not in after
