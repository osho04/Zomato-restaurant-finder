"""Groq implementation of LLMClient using the official groq SDK (architecture section 5.6).

The request uses strict structured outputs, so the reply is constrained to the
:class:`LLMResponse` schema. It is still parsed and validated here, and its content is checked
again in core/validator.py.

Edge cases: LLM-01 to LLM-09, OPS-01 (docs/edge-case.md).
"""

from __future__ import annotations

import copy
import time
from typing import Any

import groq
from pydantic import BaseModel, ValidationError

from zomato_reco.config import Settings
from zomato_reco.core.prompt_builder import PROMPT_VERSION
from zomato_reco.llm.base import LLMConfigError, LLMError, LLMRefusalError, LLMUnavailableError
from zomato_reco.logging_config import add_request_fields, get_logger
from zomato_reco.models import LLMResponse

log = get_logger(__name__)

MAX_RETRIES = 2  # the SDK retries 429, 5xx, timeouts and connection errors (LLM-04 to LLM-06)
TEMPERATURE = 0.3  # low, so rankings stay stable while explanations still vary
# Only these models accept reasoning_effort low/medium/high and include_reasoning.
REASONING_MODEL_PREFIX = "openai/gpt-oss"
_MAX_ERROR_DETAIL = 300


def strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The model's JSON schema adjusted for Groq strict mode.

    Strict mode requires every property to be listed in ``required`` (optional values are
    expressed as a union with null) and ``additionalProperties: false`` on every object.
    """

    def tighten(node: Any) -> Any:
        if isinstance(node, list):
            return [tighten(item) for item in node]
        if not isinstance(node, dict):
            return node
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key in ("properties", "$defs"):  # keys here are names, not schema keywords
                out[key] = {name: tighten(sub) for name, sub in value.items()}
            elif key not in ("title", "default"):
                out[key] = tighten(value)
        if out.get("type") == "object":
            out["required"] = list(out.get("properties", {}))
            out["additionalProperties"] = False
        return out

    return tighten(copy.deepcopy(model.model_json_schema()))


RESPONSE_FORMAT: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "restaurant_recommendations",
        "strict": True,
        "schema": strict_schema(LLMResponse),
    },
}


class GroqClient:
    """Calls a Groq-hosted model. Holds no per-request state, so it is safe to share (UI-13)."""

    def __init__(self, settings: Settings, client: groq.Groq | None = None) -> None:
        self._settings = settings
        if client is None and settings.groq_api_key is not None:
            # Passed explicitly: a key that lives only in .env is not in os.environ.
            client = groq.Groq(
                api_key=settings.groq_api_key.get_secret_value(),
                timeout=settings.llm_timeout_s,
                max_retries=MAX_RETRIES,
            )
        self._client = client
        if client is None:  # LLM-01: the app still runs, using the fallback ranker
            log.warning("llm_api_key_missing", extra={"setting": "GROQ_API_KEY"})

    def rank(self, system: str, user: str) -> LLMResponse:
        if self._client is None:
            raise LLMConfigError("GROQ_API_KEY is not set. Add it to .env or the environment.")
        request: dict[str, Any] = {
            "model": self._settings.llm_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": RESPONSE_FORMAT,
            "max_completion_tokens": self._settings.llm_max_tokens,
            "temperature": TEMPERATURE,
        }
        if self._settings.llm_model.startswith(REASONING_MODEL_PREFIX):
            request["reasoning_effort"] = self._settings.llm_effort
            request["include_reasoning"] = False

        started = time.perf_counter()
        try:
            completion = self._client.chat.completions.create(**request)
        except groq.GroqError as exc:
            raise self._translate(exc, _elapsed_ms(started)) from exc
        return self._parse(completion, _elapsed_ms(started))

    # ------------------------------------------------------------------ response

    def _parse(self, completion: Any, latency_ms: int) -> LLMResponse:
        choices = getattr(completion, "choices", None)
        if not choices:
            raise LLMUnavailableError("Groq returned no choices.")
        choice = choices[0]
        usage = getattr(completion, "usage", None)
        tokens = {
            "tokens_in": getattr(usage, "prompt_tokens", None),
            "tokens_out": getattr(usage, "completion_tokens", None),
        }
        add_request_fields(**tokens)  # OPS-03
        log.info(
            "llm_call",
            extra={
                "model": self._settings.llm_model,
                "effort": self._settings.llm_effort,
                "prompt_version": PROMPT_VERSION,
                "latency_ms": latency_ms,
                **tokens,
                "finish_reason": choice.finish_reason,
            },
        )
        refusal = getattr(choice.message, "refusal", None)
        if refusal or choice.finish_reason == "content_filter":  # LLM-07
            log.warning("llm_refusal", extra={"finish_reason": choice.finish_reason})
            raise LLMRefusalError("The model declined to answer.")
        if choice.finish_reason == "length":  # LLM-08
            log.warning(
                "llm_output_truncated",
                extra={"setting": "LLM_MAX_TOKENS", "value": self._settings.llm_max_tokens},
            )
            raise LLMUnavailableError("The reply was cut off at LLM_MAX_TOKENS.")
        content = choice.message.content
        if not content:  # LLM-09
            raise LLMUnavailableError("Groq returned an empty reply.")
        try:
            return LLMResponse.model_validate_json(content)
        except ValidationError as exc:  # LLM-09
            log.warning("llm_reply_invalid", extra={"errors": exc.error_count()})
            raise LLMUnavailableError("The reply did not match the expected schema.") from exc

    # ------------------------------------------------------------------ errors

    def _translate(self, exc: groq.GroqError, latency_ms: int) -> LLMError:
        """Map an SDK exception to a project error, most specific first (LLM-02 to LLM-06)."""
        status = getattr(exc, "status_code", None)
        code, detail = _error_body(exc)
        error: LLMError
        if isinstance(exc, groq.AuthenticationError | groq.PermissionDeniedError):
            error = LLMConfigError("Groq rejected the API key. Check GROQ_API_KEY.")
            detail = None
        elif isinstance(exc, groq.NotFoundError):
            error = LLMConfigError(
                f"Model {self._settings.llm_model!r} was not found. Check LLM_MODEL."
            )
        elif isinstance(exc, groq.BadRequestError) and code == "json_validate_failed":
            error = LLMUnavailableError("The model failed to produce JSON matching the schema.")
        elif isinstance(exc, groq.BadRequestError | groq.UnprocessableEntityError):
            error = LLMConfigError(
                "Groq rejected the request. Check LLM_MODEL (it must support strict structured "
                "outputs), LLM_EFFORT and LLM_MAX_TOKENS."
            )
        elif status == 413:
            error = LLMConfigError(
                "The request is too large for the model or your Groq rate-limit tier. Lower "
                "MAX_CANDIDATES or LLM_MAX_TOKENS."
            )
        elif isinstance(exc, groq.RateLimitError):
            error = LLMUnavailableError("Groq rate limit reached.")
        elif isinstance(exc, groq.APITimeoutError):
            error = LLMUnavailableError("The request to Groq timed out.")
        elif isinstance(exc, groq.APIConnectionError):
            error = LLMUnavailableError("Could not connect to Groq.")
        elif status is not None:
            error = LLMUnavailableError(f"Groq returned HTTP {status}.")
        else:
            error = LLMUnavailableError("The Groq request failed.")

        # Type, status and the API's own message only: never headers or the request (OPS-01).
        fields = {
            "error": type(exc).__name__,
            "status": status,
            "code": code,
            "detail": detail,
            "model": self._settings.llm_model,
            "latency_ms": latency_ms,
        }
        level = log.error if isinstance(error, LLMConfigError) else log.warning
        level("llm_call_failed", extra={k: v for k, v in fields.items() if v is not None})
        return error


def _error_body(exc: groq.GroqError) -> tuple[str | None, str | None]:
    """``(code, message)`` from the API's error body, if there is one."""
    body = getattr(exc, "body", None)
    error = body.get("error", body) if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return None, None
    code, message = error.get("code"), error.get("message")
    return (
        str(code) if code else None,
        str(message)[:_MAX_ERROR_DETAIL] if message else None,
    )


def _elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
