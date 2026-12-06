"""Settings validation. IDs refer to docs/edge-case.md."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from zomato_reco.config import PROJECT_ROOT, Settings


def test_CFG_01_no_env_file_uses_defaults_and_no_key(make_settings) -> None:
    settings = make_settings()
    assert settings.groq_api_key is None
    assert settings.has_api_key is False


def test_CFG_01_blank_api_key_is_treated_as_missing(make_settings) -> None:
    assert make_settings(groq_api_key="   ").has_api_key is False


def test_CFG_02_invalid_number_names_the_variable(clean_env) -> None:
    clean_env.setenv("TOP_N", "abc")
    with pytest.raises(ValidationError, match="top_n"):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"budget_low_max": 800, "budget_medium_max": 800}, "BUDGET_LOW_MAX"),
        ({"budget_low_max": 900, "budget_medium_max": 800}, "BUDGET_LOW_MAX"),
        ({"top_n": 25, "max_candidates": 20}, "TOP_N"),
        ({"min_candidates": 30, "max_candidates": 20}, "MIN_CANDIDATES"),
    ],
)
def test_CFG_03_contradictory_values_fail(make_settings, overrides, message) -> None:
    with pytest.raises(ValidationError, match=message):
        make_settings(**overrides)


@pytest.mark.parametrize(
    "field", ["top_n", "max_candidates", "min_candidates", "llm_max_tokens", "llm_timeout_s"]
)
@pytest.mark.parametrize("value", [0, -1])
def test_CFG_03_non_positive_values_fail(make_settings, field, value) -> None:
    with pytest.raises(ValidationError, match=field):
        make_settings(**{field: value})


@pytest.mark.parametrize(
    ("field", "value"),
    [("llm_effort", "extreme"), ("llm_provider", "anthropic"), ("log_level", "VERBOSE")],
)
def test_CFG_04_invalid_choice_fails(make_settings, field, value) -> None:
    with pytest.raises(ValidationError, match=field):
        make_settings(**{field: value})


def test_choices_are_case_insensitive(clean_env) -> None:
    clean_env.setenv("LLM_PROVIDER", " Fake ")
    clean_env.setenv("LLM_EFFORT", "LOW")
    clean_env.setenv("LOG_LEVEL", "debug")
    settings = Settings(_env_file=None)
    assert (settings.llm_provider, settings.llm_effort, settings.log_level) == (
        "fake",
        "low",
        "DEBUG",
    )


def test_PIPE_07_relative_paths_resolve_against_project_root(make_settings) -> None:
    settings = make_settings()
    assert settings.data_path == PROJECT_ROOT / "data" / "processed" / "restaurants.parquet"
    assert settings.raw_data_dir == PROJECT_ROOT / "data" / "raw"
    assert settings.data_path.is_absolute()


def test_PIPE_07_absolute_paths_are_kept(make_settings, tmp_path: Path) -> None:
    target = tmp_path / "custom.parquet"
    assert make_settings(data_path=target).data_path == target


def test_OPS_01_api_key_never_appears_in_repr(make_settings) -> None:
    settings = make_settings(groq_api_key="gsk_secret-value")
    assert "gsk_secret-value" not in repr(settings)
    assert "gsk_secret-value" not in str(settings)
    assert settings.groq_api_key.get_secret_value() == "gsk_secret-value"


def test_env_example_is_valid(clean_env) -> None:
    """The committed .env.example (with inline comments) must load into valid Settings."""
    settings = Settings(_env_file=PROJECT_ROOT / ".env.example")
    assert settings.llm_provider == "groq"
    assert settings.llm_effort == "medium"
    assert settings.top_n == 5
    assert settings.budget_medium_max == 600
    assert settings.has_api_key  # placeholder value is present
