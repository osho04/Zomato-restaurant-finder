"""LLM clients and factory, offline. IDs refer to docs/edge-case.md.

GroqClient is tested through the real SDK with a mock HTTP transport, so request building,
response parsing and exception mapping are exercised without network access.
"""

from __future__ import annotations

import json
import logging

import groq
import httpx
import pytest

from factories import make_candidates
from zomato_reco.core.prompt_builder import PromptBuilder
from zomato_reco.core.validator import validate
from zomato_reco.llm import (
    FakeLLMClient,
    GroqClient,
    LLMConfigError,
    LLMRefusalError,
    LLMUnavailableError,
    create_llm_client,
)
from zomato_reco.llm.groq_client import RESPONSE_FORMAT
from zomato_reco.models import LLMResponse, SelectionResult, UserPreferences

GOOD = {"recommendations": [{"ref": "R1", "rank": 1, "explanation": "Good."}], "summary": None}


def completion(content: str | None = None, finish_reason: str = "stop", **message) -> dict:
    return {
        "id": "x",
        "object": "chat.completion",
        "created": 0,
        "model": "openai/gpt-oss-120b",
        "choices": [
            {
                "index": 0,
                "finish_reason": finish_reason,
                "message": {
                    "role": "assistant",
                    "content": json.dumps(GOOD) if content is None else content,
                    **message,
                },
            }
        ],
        "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
    }


@pytest.fixture
def logs(caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(logging.getLogger("zomato_reco"), "propagate", True)
    caplog.set_level(logging.INFO, logger="zomato_reco")
    return caplog


@pytest.fixture
def make_client(make_settings):
    """A GroqClient whose HTTP calls are answered by ``handler``; returns (client, requests)."""

    def _make(handler, **overrides: object):
        settings = make_settings(groq_api_key="gsk_test-secret", **overrides)
        requests: list[dict] = []

        def record(request: httpx.Request) -> httpx.Response:
            requests.append(json.loads(request.content))
            return handler(request)

        sdk = groq.Groq(
            api_key="gsk_test-secret",
            max_retries=0,
            http_client=httpx.Client(transport=httpx.MockTransport(record)),
        )
        return GroqClient(settings, client=sdk), requests

    return _make


def reply(status: int = 200, body: dict | None = None):
    return lambda request: httpx.Response(status, json=body if body is not None else completion())


def api_error(status: int, code: str | None = None):
    return reply(status, {"error": {"message": "boom", "type": "t", "code": code}})


def test_request_uses_strict_structured_output(make_client) -> None:
    client, requests = make_client(reply(), llm_effort="low", llm_max_tokens=1234)
    result = client.rank("sys", "usr")
    assert result == LLMResponse.model_validate(GOOD)
    [sent] = requests
    assert sent["model"] == "openai/gpt-oss-120b"
    assert sent["messages"] == [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "usr"},
    ]
    assert sent["max_completion_tokens"] == 1234
    assert sent["reasoning_effort"] == "low"
    assert sent["include_reasoning"] is False
    assert sent["response_format"] == RESPONSE_FORMAT


def test_reasoning_parameters_only_for_gpt_oss(make_client) -> None:
    client, requests = make_client(reply(), llm_model="qwen/qwen3.8-27b")
    client.rank("s", "u")
    assert "reasoning_effort" not in requests[0] and "include_reasoning" not in requests[0]


def test_schema_meets_strict_mode_rules() -> None:
    schema = RESPONSE_FORMAT["json_schema"]["schema"]
    assert RESPONSE_FORMAT["json_schema"]["strict"] is True
    for obj in (schema, schema["$defs"]["LLMPick"]):
        assert obj["additionalProperties"] is False
        assert obj["required"] == list(obj["properties"])
    assert {"type": "null"} in schema["properties"]["summary"]["anyOf"]
    assert '"default"' not in json.dumps(schema)


def test_call_is_logged_with_usage_and_prompt_version(make_client, logs) -> None:
    client, _ = make_client(reply())
    client.rank("s", "u")
    [record] = [r for r in logs.records if r.getMessage() == "llm_call"]
    assert (record.tokens_in, record.tokens_out) == (100, 20)
    assert record.model == "openai/gpt-oss-120b"
    assert record.prompt_version
    assert record.latency_ms >= 0


def test_sdk_is_configured_from_settings(make_settings) -> None:
    client = GroqClient(make_settings(groq_api_key="gsk_x", llm_timeout_s=7))
    assert client._client.api_key == "gsk_x"
    assert client._client.timeout == 7
    assert client._client.max_retries == 2


def test_LLM_01_missing_key_warns_then_raises_config_error(make_settings, logs) -> None:
    client = GroqClient(make_settings())
    assert "llm_api_key_missing" in logs.messages
    with pytest.raises(LLMConfigError, match="GROQ_API_KEY"):
        client.rank("s", "u")


@pytest.mark.parametrize(
    ("status", "code", "error", "message"),
    [
        (401, None, LLMConfigError, "GROQ_API_KEY"),  # LLM-02
        (403, None, LLMConfigError, "GROQ_API_KEY"),
        (404, "model_not_found", LLMConfigError, "LLM_MODEL"),  # LLM-03
        (400, None, LLMConfigError, "LLM_MODEL"),
        (422, None, LLMConfigError, "LLM_MODEL"),
        (413, "rate_limit_exceeded", LLMConfigError, "MAX_CANDIDATES"),
        (400, "json_validate_failed", LLMUnavailableError, "schema"),  # LLM-09
        (429, "rate_limit_exceeded", LLMUnavailableError, "rate limit"),  # LLM-04
        (500, None, LLMUnavailableError, "500"),  # LLM-05
        (503, None, LLMUnavailableError, "503"),
        (498, None, LLMUnavailableError, "498"),
    ],
)
def test_api_errors_map_to_project_errors(make_client, status, code, error, message) -> None:
    client, _ = make_client(api_error(status, code))
    with pytest.raises(error, match=message):
        client.rank("s", "u")


@pytest.mark.parametrize(
    ("exception", "message"),
    [(httpx.ConnectError, "connect"), (httpx.ReadTimeout, "timed out")],
)
def test_LLM_06_network_errors_are_unavailable(make_client, exception, message) -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise exception("nope", request=request)

    client, _ = make_client(fail)
    with pytest.raises(LLMUnavailableError, match=message):
        client.rank("s", "u")


@pytest.mark.parametrize(
    "body", [completion(finish_reason="content_filter"), completion("", refusal="I can't.")]
)
def test_LLM_07_refusal(make_client, body) -> None:
    client, _ = make_client(reply(body=body))
    with pytest.raises(LLMRefusalError):
        client.rank("s", "u")


def test_LLM_08_truncated_output(make_client) -> None:
    client, _ = make_client(reply(body=completion('{"recommendations": [', "length")))
    with pytest.raises(LLMUnavailableError, match="LLM_MAX_TOKENS"):
        client.rank("s", "u")


@pytest.mark.parametrize(
    "body",
    [
        completion(""),
        completion("not json"),
        completion('{"summary": "no picks key"}'),
        {**completion(), "choices": []},
    ],
)
def test_LLM_09_unusable_reply(make_client, body) -> None:
    client, _ = make_client(reply(body=body))
    with pytest.raises(LLMUnavailableError):
        client.rank("s", "u")


@pytest.mark.parametrize("status", [401, 400, 500])
def test_OPS_01_key_never_reaches_logs_or_errors(make_client, logs, status) -> None:
    client, _ = make_client(api_error(status))
    with pytest.raises((LLMConfigError, LLMUnavailableError)) as caught:
        client.rank("s", "u")
    logged = " ".join(str(vars(r)) for r in logs.records)
    assert "gsk_test-secret" not in logged + str(caught.value)


@pytest.mark.parametrize(("provider", "kind"), [("fake", FakeLLMClient), ("groq", GroqClient)])
def test_factory_follows_LLM_PROVIDER(make_settings, provider, kind) -> None:
    assert isinstance(create_llm_client(make_settings(llm_provider=provider)), kind)


def test_fake_client_picks_in_score_order_and_passes_validation(make_settings) -> None:
    settings = make_settings(llm_provider="fake", top_n=3)
    selection = SelectionResult(candidates=make_candidates(6))
    prefs = UserPreferences(location="Indiranagar", budget="low")
    system, user = PromptBuilder(settings).build(prefs, selection)
    client = create_llm_client(settings)
    result = client.rank(system, user)
    assert [p.ref for p in result.recommendations] == ["R1", "R2", "R3"]
    assert result == client.rank(system, user)
    recs, summary = validate(result, selection.candidates, 3)
    assert all(r.ai_explained and r.explanation for r in recs)
    assert summary


def test_fake_client_rejects_a_prompt_without_candidates() -> None:
    with pytest.raises(LLMUnavailableError):
        FakeLLMClient().rank("s", "u")
