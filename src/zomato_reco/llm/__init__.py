"""LLM provider package. :func:`create_llm_client` picks the implementation from LLM_PROVIDER."""

from __future__ import annotations

from zomato_reco.config import Settings, get_settings
from zomato_reco.llm.base import (
    LLMClient,
    LLMConfigError,
    LLMError,
    LLMRefusalError,
    LLMUnavailableError,
)
from zomato_reco.llm.fake_client import FakeLLMClient
from zomato_reco.llm.groq_client import GroqClient

__all__ = [
    "FakeLLMClient",
    "GroqClient",
    "LLMClient",
    "LLMConfigError",
    "LLMError",
    "LLMRefusalError",
    "LLMUnavailableError",
    "create_llm_client",
]


def create_llm_client(settings: Settings | None = None) -> LLMClient:
    settings = settings or get_settings()
    if settings.llm_provider == "fake":
        return FakeLLMClient(top_n=settings.top_n)
    return GroqClient(settings)
