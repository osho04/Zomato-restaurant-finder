"""Phase 0 smoke tests: the package imports and settings build with their defaults."""

from __future__ import annotations

import importlib

import pytest

import zomato_reco

MODULES = [
    "zomato_reco.config",
    "zomato_reco.models",
    "zomato_reco.logging_config",
    "zomato_reco.ingestion.loader",
    "zomato_reco.ingestion.cleaner",
    "zomato_reco.ingestion.pipeline",
    "zomato_reco.data.repository",
    "zomato_reco.core.budget",
    "zomato_reco.core.scoring",
    "zomato_reco.core.candidate_selector",
    "zomato_reco.core.prompt_builder",
    "zomato_reco.core.validator",
    "zomato_reco.core.fallback",
    "zomato_reco.llm.base",
    "zomato_reco.llm.groq_client",
    "zomato_reco.llm.fake_client",
    "zomato_reco.services.recommender",
    "zomato_reco.__main__",
]


def test_package_has_version() -> None:
    assert zomato_reco.__version__ == "0.1.0"


@pytest.mark.parametrize("module", MODULES)
def test_module_imports(module: str) -> None:
    importlib.import_module(module)


def test_settings_build_with_defaults(make_settings) -> None:
    settings = make_settings()
    assert settings.llm_provider == "groq"
    assert settings.llm_model == "openai/gpt-oss-120b"
    assert settings.llm_effort == "medium"
    assert settings.top_n == 5
    assert settings.max_candidates == 20
    assert settings.min_candidates == 5
    assert (settings.budget_low_max, settings.budget_medium_max) == (300, 600)
    assert settings.log_level == "INFO"
