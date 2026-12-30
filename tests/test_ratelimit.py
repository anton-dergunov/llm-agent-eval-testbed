import json
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest
from openai import APIStatusError, RateLimitError

from src import llm
from src.llm import RateLimiter


class FakeClock:
    def __init__(self, start: float = 0.0):
        self.now = start

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def test_rate_limiter_does_not_sleep_under_the_cap():
    clock = FakeClock()
    limiter = RateLimiter(max_per_minute=3)
    with patch("src.llm.time.monotonic", clock.monotonic), patch("src.llm.time.sleep", clock.sleep):
        limiter.acquire()
        limiter.acquire()
        limiter.acquire()
    assert clock.now == 0.0  # no sleeping needed, cap not reached


def test_rate_limiter_sleeps_until_window_clears_when_cap_is_reached():
    clock = FakeClock()
    limiter = RateLimiter(max_per_minute=2)
    with patch("src.llm.time.monotonic", clock.monotonic), patch("src.llm.time.sleep", clock.sleep):
        limiter.acquire()  # t=0
        clock.now = 1.0
        limiter.acquire()  # t=1, cap (2) now reached
        clock.now = 2.0
        limiter.acquire()  # must wait until the t=0 call is >=60s old
    assert clock.now == 60.0


def _fake_response(text: str = "hello", prompt_tokens_details=None):
    message = SimpleNamespace(content=text, tool_calls=None)
    choice = SimpleNamespace(message=message)
    usage = SimpleNamespace(
        prompt_tokens=10,
        completion_tokens=5,
        total_tokens=15,
        prompt_tokens_details=prompt_tokens_details,
    )
    return SimpleNamespace(choices=[choice], usage=usage)


class FlakyClient:
    def __init__(self, fail_times: int, exc_factory):
        self.calls = 0
        self.fail_times = fail_times
        self.exc_factory = exc_factory
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise self.exc_factory()
        return _fake_response()


def _rate_limit_error() -> RateLimitError:
    req = httpx.Request("POST", "https://example.com")
    resp = httpx.Response(status_code=429, request=req)
    return RateLimitError("rate limited", response=resp, body=None)


def _bad_request_error() -> APIStatusError:
    req = httpx.Request("POST", "https://example.com")
    resp = httpx.Response(status_code=400, request=req)
    return APIStatusError("bad request", response=resp, body=None)


@pytest.fixture(autouse=True)
def _no_real_rate_limiting_or_sleeping(monkeypatch):
    # isolate the retry logic under test from the shared limiter/real clock
    monkeypatch.setattr(llm, "_limiter", SimpleNamespace(acquire=lambda: None))
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)


def test_chat_retries_on_rate_limit_then_succeeds(monkeypatch):
    client = FlakyClient(fail_times=2, exc_factory=_rate_limit_error)
    monkeypatch.setattr(llm, "get_client", lambda: client)

    result = llm.chat([{"role": "user", "content": "hi"}])

    assert result.text == "hello"
    assert client.calls == 3


def _json_decode_error() -> json.JSONDecodeError:
    return json.JSONDecodeError("Expecting value", "", 0)


def test_chat_retries_on_malformed_response_body_then_succeeds(monkeypatch):
    """Regression for a live failure: the openai SDK's own response.json() call can raise
    JSONDecodeError when the gateway returns a truncated/malformed raw HTTP body - a transient
    transport hiccup, not a judge-content parsing problem (that's a separate layer, handled in
    judge.py). This must be retried like any other transient error, not crash the whole run."""
    client = FlakyClient(fail_times=2, exc_factory=_json_decode_error)
    monkeypatch.setattr(llm, "get_client", lambda: client)

    result = llm.chat([{"role": "user", "content": "hi"}])

    assert result.text == "hello"
    assert client.calls == 3


def test_chat_does_not_retry_non_retryable_status(monkeypatch):
    client = FlakyClient(fail_times=99, exc_factory=_bad_request_error)
    monkeypatch.setattr(llm, "get_client", lambda: client)

    with pytest.raises(APIStatusError):
        llm.chat([{"role": "user", "content": "hi"}])

    assert client.calls == 1


def test_chat_gives_up_after_max_retries(monkeypatch):
    client = FlakyClient(fail_times=99, exc_factory=_rate_limit_error)
    monkeypatch.setattr(llm, "get_client", lambda: client)

    with pytest.raises(RateLimitError):
        llm.chat([{"role": "user", "content": "hi"}])

    assert client.calls == llm.config.LLM_MAX_RETRIES


class RecordingClient:
    """Captures the kwargs passed to chat.completions.create instead of
    exercising retry behaviour - used to check which model string chat()
    actually sends."""

    def __init__(self, response=None):
        self.received_kwargs: dict | None = None
        self.response = response or _fake_response()
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.received_kwargs = kwargs
        return self.response


def test_chat_uses_explicit_model_override_when_given(monkeypatch):
    client = RecordingClient()
    monkeypatch.setattr(llm, "get_client", lambda: client)

    llm.chat([{"role": "user", "content": "hi"}], model="some-other-model")

    assert client.received_kwargs["model"] == "some-other-model"


def test_chat_defaults_to_config_model_when_no_override_given(monkeypatch):
    client = RecordingClient()
    monkeypatch.setattr(llm, "get_client", lambda: client)

    llm.chat([{"role": "user", "content": "hi"}])

    assert client.received_kwargs["model"] == llm.config.BOT_MODEL


def test_chat_defaults_temperature_to_bot_temperature_when_omitted(monkeypatch):
    client = RecordingClient()
    monkeypatch.setattr(llm, "get_client", lambda: client)

    llm.chat([{"role": "user", "content": "hi"}])

    assert client.received_kwargs["temperature"] == llm.config.BOT_TEMPERATURE


def test_chat_uses_explicit_temperature_override_when_given(monkeypatch):
    client = RecordingClient()
    monkeypatch.setattr(llm, "get_client", lambda: client)

    llm.chat([{"role": "user", "content": "hi"}], temperature=0.9)

    assert client.received_kwargs["temperature"] == 0.9


def test_chat_omits_response_format_when_not_given(monkeypatch):
    client = RecordingClient()
    monkeypatch.setattr(llm, "get_client", lambda: client)

    llm.chat([{"role": "user", "content": "hi"}])

    assert "response_format" not in client.received_kwargs


def test_chat_passes_response_format_when_given(monkeypatch):
    client = RecordingClient()
    monkeypatch.setattr(llm, "get_client", lambda: client)

    llm.chat([{"role": "user", "content": "hi"}], response_format={"type": "json_object"})

    assert client.received_kwargs["response_format"] == {"type": "json_object"}


def test_chat_extracts_openrouter_cache_usage(monkeypatch):
    details = SimpleNamespace(cached_tokens=7, cache_write_tokens=3)
    client = RecordingClient(response=_fake_response(prompt_tokens_details=details))
    monkeypatch.setattr(llm, "get_client", lambda: client)

    result = llm.chat([{"role": "user", "content": "hi"}])

    assert result.usage["cached_tokens"] == 7
    assert result.usage["cache_write_tokens"] == 3


def test_chat_adds_openrouter_session_id_without_losing_zdr(monkeypatch):
    client = RecordingClient()
    monkeypatch.setattr(llm, "get_client", lambda: client)
    monkeypatch.setattr(llm.config, "LLM_PROVIDER", "openrouter")

    with llm.request_context(session_id="eval-session-1"):
        llm.chat([{"role": "user", "content": "hi"}])

    assert client.received_kwargs["extra_body"]["provider"] == {"zdr": True}
    assert client.received_kwargs["extra_body"]["session_id"] == "eval-session-1"


def test_chat_adds_anthropic_cache_control_only_when_enabled(monkeypatch):
    client = RecordingClient()
    monkeypatch.setattr(llm, "get_client", lambda: client)
    monkeypatch.setattr(llm.config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(llm.config, "OPENROUTER_PROMPT_CACHE", True)
    monkeypatch.setattr(llm.config, "OPENROUTER_CACHE_TTL", "1h")

    llm.chat([{"role": "user", "content": "hi"}], model="anthropic/claude-sonnet-4.5")

    assert client.received_kwargs["extra_body"]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}


def test_chat_does_not_add_cache_control_for_non_anthropic_models(monkeypatch):
    client = RecordingClient()
    monkeypatch.setattr(llm, "get_client", lambda: client)
    monkeypatch.setattr(llm.config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(llm.config, "OPENROUTER_PROMPT_CACHE", True)

    llm.chat([{"role": "user", "content": "hi"}], model="google/gemini-2.5-flash")

    assert "cache_control" not in client.received_kwargs["extra_body"]


def test_chat_adds_vertex_publisher_prefix_to_a_native_gemini_model_name(monkeypatch):
    client = RecordingClient()
    monkeypatch.setattr(llm, "get_client", lambda: client)
    monkeypatch.setattr(llm.config, "LLM_PROVIDER", "vertex")

    llm.chat([{"role": "user", "content": "hi"}], model="gemini-2.5-pro")

    assert client.received_kwargs["model"] == "google/gemini-2.5-pro"


def test_vertex_openai_base_uses_configured_project_and_location(monkeypatch):
    monkeypatch.setattr(llm.config, "VERTEX_PROJECT", "project-123")
    monkeypatch.setattr(llm.config, "VERTEX_LOCATION", "us-central1")

    assert llm._vertex_openai_base() == (
        "https://aiplatform.googleapis.com/v1/projects/project-123/locations/us-central1/endpoints/openapi"
    )


def test_chat_can_turn_zero_data_retention_routing_off(monkeypatch):
    client = RecordingClient()
    monkeypatch.setattr(llm, "get_client", lambda: client)
    monkeypatch.setattr(llm.config, "LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(llm.config, "OPENROUTER_ZDR", False)

    llm.chat([{"role": "user", "content": "hi"}])

    assert "provider" not in client.received_kwargs["extra_body"]


def test_chat_retries_when_tool_arguments_are_not_valid_json(monkeypatch):
    def response(arguments):
        call = SimpleNamespace(id="1", function=SimpleNamespace(name="t", arguments=arguments))
        message = SimpleNamespace(content="", tool_calls=[call])
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None)

    replies = iter([response('{"a": '), response('{"a": 1}')])
    create = lambda **kwargs: next(replies)  # noqa: E731
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(llm, "get_client", lambda: client)
    monkeypatch.setattr(llm.time, "sleep", lambda seconds: None)

    result = llm.chat([{"role": "user", "content": "hi"}])

    assert result.tool_calls[0].arguments == {"a": 1}
