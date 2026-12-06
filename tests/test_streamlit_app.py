"""Streamlit UI, run headless with Streamlit's AppTest on the fixture data. Offline.

IDs refer to docs/edge-case.md.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from zomato_reco.config import Settings
from zomato_reco.ingestion import pipeline
from zomato_reco.llm import FakeLLMClient, LLMUnavailableError
from zomato_reco.models import Budget, LLMPick, LLMResponse

APP = str(Path(__file__).parents[1] / "app" / "streamlit_app.py")
FIXTURE = Path(__file__).parent / "fixtures" / "sample_zomato.csv"
TIMEOUT_S = 30


@pytest.fixture(scope="module")
def parquet(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("ui") / "restaurants.parquet"
    pipeline.run_pipeline(Settings(_env_file=None), csv_path=FIXTURE, output_path=path)
    return path


@pytest.fixture(autouse=True)
def isolated(clean_env: pytest.MonkeyPatch, parquet: Path):
    """Ignore the developer's .env, use the fixture data and leave no cache or log handler."""
    clean_env.setitem(Settings.model_config, "env_file", None)
    clean_env.setenv("DATA_PATH", str(parquet))
    clean_env.setenv("LLM_PROVIDER", "fake")
    logger = logging.getLogger("zomato_reco")
    handlers, level, propagate = list(logger.handlers), logger.level, logger.propagate
    logger.handlers = []
    st.cache_resource.clear()
    st.cache_data.clear()
    yield clean_env
    st.cache_resource.clear()
    st.cache_data.clear()
    logger.handlers, logger.propagate = handlers, propagate
    logger.setLevel(level)


@pytest.fixture
def llm_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Records every call to the fake client."""
    calls: list[str] = []
    original = FakeLLMClient.rank

    def counting(self, system, user):
        calls.append(user)
        return original(self, system, user)

    monkeypatch.setattr(FakeLLMClient, "rank", counting)
    return calls


def start() -> AppTest:
    return AppTest.from_file(APP, default_timeout=TIMEOUT_S).run()


def submit(
    at: AppTest,
    location: str = "Banashankari",
    budget: str = "high",
    *,
    cuisines: list[str] | None = None,
    min_rating: float = 0.0,
    include_unrated: bool = False,
    extra: str = "",
    picks: list[str] | None = None,
) -> AppTest:
    at.selectbox[0].set_value(location)
    at.segmented_control[0].set_value(Budget(budget))
    at.multiselect[0].set_value(cuisines or [])
    at.slider[0].set_value(min_rating)
    at.toggle[0].set_value(include_unrated)
    at.pills[0].set_value(picks or [])
    at.text_input[0].set_value(extra)
    at.button[0].click()
    return at.run()


def texts(elements) -> str:
    return "\n".join(str(e.value) for e in elements)


def page(at: AppTest) -> str:
    """The HTML blocks: header, welcome panel, results header, summary, empty state, cards."""
    return "\n".join(e.proto.body for e in at.get("html"))


def cards(at: AppTest) -> list[str]:
    return [e.proto.body for e in at.get("html") if e.proto.body.startswith('<article class="card')]


def test_first_load_shows_the_form_and_no_results() -> None:
    at = start()
    assert not at.exception and not at.error
    assert "Covers restaurants in Bangalore" in page(at)  # OPS-04
    assert "Indiranagar" in at.selectbox[0].options
    assert at.segmented_control[0].options == ["Low", "Medium", "High"]
    assert "Low: up to ₹300 · Medium: ₹301–600 · High: over ₹600" in page(at)
    assert at.segmented_control[0].value == Budget.MEDIUM
    assert at.text_input[0].max_chars == 300  # FREE-02
    assert "Choose your preferences" in page(at)
    assert "Top picks in" not in page(at) and not cards(at)


def test_happy_path_card_shows_every_required_field() -> None:
    at = submit(start())
    assert not at.exception and not at.error and not at.warning
    [card] = cards(at)
    assert '<article class="card top">' in card and '<div class="rank">1</div>' in card
    assert "<h3>Jalsa</h3>" in card and "Top pick</span>" in card
    assert "North Indian</span>" in card  # cuisine chip
    assert "4.1</span><small>775 votes</small>" in card and '<div class="rating high">' in card
    assert "₹800 for two</span>" in card
    assert "Why it fits</span><p>Jalsa serves" in card  # the explanation
    assert "Banashankari · 942" in card  # UI-06: location and address
    assert "Offline demo mode" in page(at)  # summary


def test_UI_10_relaxations_are_shown() -> None:
    at = submit(start(), min_rating=4.5)
    assert "Showing 4" in texts(at.info)
    assert "<h3>Jalsa</h3>" in page(at)


def test_UI_11_no_results_shows_a_friendly_state(llm_calls) -> None:
    # Nothing near Banashankari is rated 4.5+, even after every relaxation.
    at = submit(start(), min_rating=5.0)
    assert not at.exception and not at.error
    assert not at.warning and not cards(at)  # no "AI explanations unavailable" notice
    assert "No picks found in Banashankari" in page(at)
    assert "No matches this time" in page(at)
    assert "Popular neighbourhoods: <span>" in page(at)
    assert "even after relaxing" not in texts(at.info)  # the hint replaces that message
    assert not llm_calls  # SVC-01


def test_UI_09_fallback_shows_one_notice(isolated) -> None:
    isolated.setenv("LLM_PROVIDER", "groq")  # no API key: LLM-01
    isolated.setenv("GROQ_API_KEY", "")
    at = submit(start())
    assert "AI explanations unavailable" in texts(at.warning)
    assert "Not AI-explained" not in "".join(cards(at))
    assert "At a glance</span><p>Rated 4.1 by 775 diners" in page(at)


def test_topped_up_cards_are_marked(monkeypatch) -> None:
    def one_pick(self, system, user):
        return LLMResponse(recommendations=[LLMPick(ref="R1", rank=1, explanation="Only one.")])

    monkeypatch.setattr(FakeLLMClient, "rank", one_pick)
    at = submit(start(), "Indiranagar", "medium")
    assert ["Not AI-explained" in card for card in cards(at)] == [False, True, True, True, True]
    assert not at.warning


def test_UI_08_unrated_places_are_labelled_new() -> None:
    at = submit(start(), "Indiranagar", "medium", min_rating=5.0)
    assert "rating new" not in page(at)
    # Only unrated places can pass a 4.5+ filter here, so opting in must show them.
    at = submit(at, "Indiranagar", "medium", min_rating=4.5, include_unrated=True)
    assert '<div class="rating new"><span class="score">New</span>' in page(at)


def test_LLM_33_model_text_is_never_read_as_html(monkeypatch) -> None:
    nasty = '**bold** [link](http://evil.invalid) <img src=x onerror="alert(1)">'

    def markup(self, system, user):
        return LLMResponse(
            recommendations=[LLMPick(ref="R1", rank=1, explanation=nasty)], summary=nasty
        )

    monkeypatch.setattr(FakeLLMClient, "rank", markup)
    at = submit(start())
    assert "<img" not in page(at)
    assert page(at).count("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;") == 2
    assert "evil.invalid" not in texts(at.markdown)


def test_user_text_is_escaped_in_the_preference_chips() -> None:
    at = submit(start(), extra="<script>alert(1)</script>")
    assert "<script>" not in page(at)
    assert "&lt;script&gt;" in page(at)


def test_quick_picks_are_sent_with_the_typed_wishes(llm_calls) -> None:
    at = submit(start(), extra="near a park", picks=["Family-friendly", "Quick service"])
    assert "additional: near a park, Family-friendly, Quick service" in llm_calls[0]
    assert "“near a park, Family-friendly, Quick service”" in page(at)


def test_wishes_over_the_limit_are_flagged() -> None:
    at = submit(start(), extra="x" * 300, picks=["Family-friendly"])
    assert "first 300 characters" in texts(at.caption)


def test_UI_02_repeat_submits_reuse_the_cached_result(llm_calls) -> None:
    at = submit(start())
    at = submit(at)
    assert len(llm_calls) == 1
    submit(at, extra="quiet")
    assert len(llm_calls) == 2


def test_fallback_results_are_not_cached(monkeypatch) -> None:
    calls: list[int] = []

    def down(self, system, user):
        calls.append(1)
        raise LLMUnavailableError("down")

    monkeypatch.setattr(FakeLLMClient, "rank", down)
    submit(submit(start()))
    assert len(calls) == 2


def test_UI_03_old_results_stay_until_the_next_submit(llm_calls) -> None:
    at = submit(start())
    at.selectbox[0].set_value("Whitefield")
    at.run()  # a rerun without a submit
    assert "<h2>Top picks in Banashankari</h2>" in page(at)
    assert "<h3>Jalsa</h3>" in page(at)
    assert len(llm_calls) == 1


def test_UI_01_missing_data_shows_setup_instructions(isolated, tmp_path) -> None:
    isolated.setenv("DATA_PATH", str(tmp_path / "absent.parquet"))
    at = start()
    assert not at.exception
    assert "data isn't ready" in texts(at.error)
    assert "python scripts/build_data.py" in texts(at.code)
    assert not at.button


def test_invalid_configuration_is_explained(isolated) -> None:
    isolated.setenv("TOP_N", "abc")
    at = start()
    assert not at.exception
    assert "Invalid configuration" in texts(at.error)
    assert "top_n" in texts(at.text)


def test_unexpected_errors_never_show_a_traceback(monkeypatch) -> None:
    def boom(self):
        raise KeyError("internal detail")

    monkeypatch.setattr("zomato_reco.data.repository.RestaurantRepository.locations", boom)
    at = start()
    assert not at.exception
    assert texts(at.error) == "Something went wrong, please try again."
