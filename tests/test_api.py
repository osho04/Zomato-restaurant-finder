"""HTTP API (src/zomato_reco/api.py), run in-process on the fixture data. Offline.

IDs refer to docs/edge-case.md.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from zomato_reco import api
from zomato_reco.config import Settings
from zomato_reco.ingestion import pipeline
from zomato_reco.llm import FakeLLMClient, LLMUnavailableError
from zomato_reco.models import LLMPick, LLMResponse

FIXTURE = Path(__file__).parent / "fixtures" / "sample_zomato.csv"


@pytest.fixture(scope="module")
def parquet(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("api") / "restaurants.parquet"
    pipeline.run_pipeline(Settings(_env_file=None), csv_path=FIXTURE, output_path=path)
    return path


@pytest.fixture(autouse=True)
def isolated(clean_env: pytest.MonkeyPatch, parquet: Path):
    """Ignore the developer's .env, use the fixture data and leave no log handler behind."""
    clean_env.setitem(Settings.model_config, "env_file", None)
    clean_env.setenv("DATA_PATH", str(parquet))
    clean_env.setenv("LLM_PROVIDER", "fake")
    logger = logging.getLogger("zomato_reco")
    handlers, level, propagate = list(logger.handlers), logger.level, logger.propagate
    yield clean_env
    logger.handlers, logger.propagate = handlers, propagate
    logger.setLevel(level)


@pytest.fixture
def client():
    with TestClient(api.app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def llm_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []
    original = FakeLLMClient.rank

    def counting(self, system, user):
        calls.append(user)
        return original(self, system, user)

    monkeypatch.setattr(FakeLLMClient, "rank", counting)
    return calls


def ask(client: TestClient, **overrides: object):
    body = {"location": "Banashankari", "budget": "high", **overrides}
    return client.post("/api/recommendations", json=body)


def test_health(client) -> None:
    assert client.get("/api/health").json() == {"status": "ok", "data_loaded": True}


def test_meta_has_everything_the_form_needs(client) -> None:
    meta = client.get("/api/meta").json()
    assert meta["app_name"] == "Table Finder"
    assert "Covers restaurants in Bangalore" in meta["header_note"]  # OPS-04
    assert "Indiranagar" in meta["locations"]
    assert meta["default_location"] in meta["locations"]
    assert [b["range"] for b in meta["budgets"]] == ["up to ₹300", "₹301–600", "over ₹600"]
    assert meta["default_budget"] == "medium"
    assert meta["quick_picks"][0] == "Family-friendly"
    assert meta["max_extra_chars"] == 300
    assert meta["stats"]["restaurants"] > 0


def test_happy_path_returns_a_ranked_card(client) -> None:
    response = ask(client)
    assert response.status_code == 200
    data = response.json()
    [card] = data["result"]["recommendations"]
    assert card["rank"] == 1 and card["ai_explained"] is True
    assert card["restaurant"]["name"] == "Jalsa"
    assert card["restaurant"]["rating"] == 4.1 and card["restaurant"]["votes"] == 775
    assert card["explanation"].startswith("Jalsa serves")
    assert data["result"]["source"] == "llm"
    assert "Offline demo mode" in data["result"]["summary"]
    assert data["preferences"]["location"] == "Banashankari"
    assert data["popular_locations"] == [] and data["wishes_truncated"] is False


def test_UI_10_relaxations_become_notices(client) -> None:
    data = ask(client, min_rating=4.5).json()
    assert any("Showing 4" in notice for notice in data["notices"])


def test_UI_11_no_results_suggests_popular_places(client, llm_calls) -> None:
    data = ask(client, min_rating=5.0).json()
    assert data["result"]["recommendations"] == []
    # The "even after relaxing" message is replaced by the hint; the other relaxations stay.
    assert not any("even after relaxing" in notice for notice in data["notices"])
    assert "No matches at 5.0+. Showing 4.5+." in data["notices"]
    assert data["popular_locations"]
    assert not llm_calls  # SVC-01


def test_quick_picks_are_sent_with_the_typed_wishes(client, llm_calls) -> None:
    data = ask(client, extra="near a park", picks=["Family-friendly", "Quick service"]).json()
    assert "additional: near a park, Family-friendly, Quick service" in llm_calls[0]
    assert data["preferences"]["extra_preferences"] == "near a park, Family-friendly, Quick service"


def test_FREE_02_long_wishes_are_flagged(client) -> None:
    assert ask(client, extra="x" * 300, picks=["Family-friendly"]).json()["wishes_truncated"]


def test_zero_rating_means_any(client) -> None:
    assert ask(client, min_rating=0).json()["preferences"]["min_rating"] is None


def test_UI_02_repeat_requests_are_cached(client, llm_calls) -> None:
    ask(client)
    ask(client)
    assert len(llm_calls) == 1
    ask(client, extra="quiet")
    assert len(llm_calls) == 2


def test_UI_09_fallback_results_are_marked_and_not_cached(client, monkeypatch) -> None:
    calls: list[int] = []

    def down(self, system, user):
        calls.append(1)
        raise LLMUnavailableError("down")

    monkeypatch.setattr(FakeLLMClient, "rank", down)
    first = ask(client).json()
    ask(client)
    assert first["result"]["source"] == "fallback"
    assert first["result"]["recommendations"][0]["ai_explained"] is False
    assert len(calls) == 2


def test_model_text_is_returned_as_plain_data(client, monkeypatch) -> None:
    """The API returns text as JSON strings; the front end renders them as text, never HTML."""
    nasty = '<img src=x onerror="alert(1)">'

    def markup(self, system, user):
        return LLMResponse(
            recommendations=[LLMPick(ref="R1", rank=1, explanation=nasty)], summary=nasty
        )

    monkeypatch.setattr(FakeLLMClient, "rank", markup)
    data = ask(client).json()
    assert data["result"]["summary"] == nasty


@pytest.mark.parametrize(
    "body",
    [
        {"budget": "high"},
        {"location": "Banashankari", "budget": "luxury"},
        {"location": "Banashankari", "budget": "high", "min_rating": 7},
        {"location": "Banashankari", "budget": "high", "unexpected": True},
        {"location": "Banashankari", "budget": "high", "extra": "x" * 5000},
    ],
)
def test_invalid_requests_get_a_clean_422(client, body) -> None:
    response = client.post("/api/recommendations", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


def test_unknown_location_gets_suggestions(client) -> None:
    response = ask(client, location="Indiranagr")
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "invalid_preferences"
    assert "Indiranagar" in error["suggestions"]


def test_unknown_quick_pick_is_rejected(client) -> None:
    response = ask(client, picks=["Rooftop"])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_preferences"


def test_UI_01_missing_data_explains_the_fix(isolated, tmp_path) -> None:
    isolated.setenv("DATA_PATH", str(tmp_path / "absent.parquet"))
    with TestClient(api.app) as client:
        assert client.get("/api/health").json()["data_loaded"] is False
        response = client.get("/api/meta")
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "data_not_ready" and error["command"] == "python scripts/build_data.py"


def test_invalid_configuration_names_the_setting_not_the_value(isolated) -> None:
    isolated.setenv("TOP_N", "abc-secretish")
    with TestClient(api.app) as client:
        response = ask(client)
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "invalid_configuration"
    assert any("top_n" in problem for problem in error["problems"])
    assert "abc-secretish" not in response.text


def test_unexpected_errors_never_leak_details(client, monkeypatch) -> None:
    def boom(self):
        raise KeyError("internal detail")

    monkeypatch.setattr("zomato_reco.data.repository.RestaurantRepository.locations", boom)
    response = client.get("/api/meta")
    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "internal_error", "message": "Something went wrong, please try again."}
    }
