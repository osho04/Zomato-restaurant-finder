"""LLMClient protocol and LLM error types (architecture section 5.6).

Clients translate provider-specific failures into these errors, so the service layer never
imports a provider SDK. Every :class:`LLMError` leads to the fallback ranker.
"""

from __future__ import annotations

from typing import Protocol

from zomato_reco.models import LLMResponse


class LLMError(Exception):
    """Base class: the LLM could not provide a usable response."""


class LLMUnavailableError(LLMError):
    """Transient or response problem: rate limit, server error, network, timeout, bad output."""


class LLMConfigError(LLMError):
    """The request can't succeed until a setting is fixed: key, model or request size."""


class LLMRefusalError(LLMError):
    """The model declined to answer."""


class LLMClient(Protocol):
    def rank(self, system: str, user: str) -> LLMResponse:
        """Rank the candidates described in ``user``. Raises :class:`LLMError` on failure."""
        ...
