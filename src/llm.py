"""Thin client around an OpenAI-compatible chat endpoint - OpenRouter by default,
or Gemini Developer API / Vertex AI's compatible endpoints (config.LLM_PROVIDER).

Adds: a process-wide rate limiter (config.RATE_LIMIT_RPM), retry with
exponential backoff on transient errors, and a running token/cost counter.
Prints the provider/model/prompt version on every call so a stale run is
always obvious from its own output.
"""

import json
import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    InternalServerError,
    OpenAI,
    RateLimitError,
)
from tqdm import tqdm

from . import config

# json.JSONDecodeError is included because a truncated/malformed raw HTTP response body from
# the gateway (a transient transport hiccup, not a model/content problem) makes the openai SDK's
# own response.json() call raise this - it happens before we ever see resp.choices[0], so it's
# not the same thing as our own judge-content parsing in judge.py, and needs its own retry here.
_RETRYABLE_EXCEPTIONS = (RateLimitError, APIConnectionError, APITimeoutError, InternalServerError, json.JSONDecodeError)


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict
    # Gemini 3's thinking models attach a `thought_signature` here (under
    # extra_content.google) that MUST be echoed back verbatim on the
    # follow-up call carrying this tool call, or the API rejects the
    # request. Opaque to us - just round-tripped as-is.
    extra_content: dict | None = None


@dataclass
class ChatResult:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict = field(default_factory=dict)


class RateLimiter:
    """Caps outgoing calls to `max_per_minute` using a sliding window.
    Blocks (sleeps) the caller rather than dropping/erroring."""

    def __init__(self, max_per_minute: int):
        self.max_per_minute = max_per_minute
        self._timestamps: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        with self._lock:
            self._evict(time.monotonic())
            if len(self._timestamps) >= self.max_per_minute:
                sleep_for = 60 - (time.monotonic() - self._timestamps[0])
                if sleep_for > 0:
                    time.sleep(sleep_for)
                self._evict(time.monotonic())
            self._timestamps.append(time.monotonic())

    def _evict(self, now: float) -> None:
        while self._timestamps and now - self._timestamps[0] >= 60:
            self._timestamps.popleft()


_limiter = RateLimiter(config.RATE_LIMIT_RPM)
_client: OpenAI | None = None
_usage_totals = {
    "calls": 0,
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "cached_tokens": 0,
    "cache_write_tokens": 0,
}
_usage_lock = threading.Lock()
_request_context = threading.local()


def get_client() -> OpenAI:
    global _client
    if _client is None:
        if config.LLM_PROVIDER == "openrouter":
            _client = OpenAI(api_key=config.OPENROUTER_API_KEY, base_url=config.OPENROUTER_API_BASE)
        elif config.LLM_PROVIDER == "gemini":
            _client = OpenAI(api_key=config.GEMINI_API_KEY, base_url=config.GEMINI_API_BASE)
        elif config.LLM_PROVIDER == "vertex":
            _client = OpenAI(api_key=_vertex_access_token(), base_url=_vertex_openai_base())
        else:
            raise ValueError(f"unsupported MERIDIAN_LLM_PROVIDER: {config.LLM_PROVIDER!r}")
    return _client


def _vertex_openai_base() -> str:
    if not config.VERTEX_PROJECT:
        raise ValueError(
            "Vertex AI requires MERIDIAN_VERTEX_PROJECT or GOOGLE_CLOUD_PROJECT to be set"
        )
    return (
        "https://aiplatform.googleapis.com/v1/projects/"
        f"{config.VERTEX_PROJECT}/locations/{config.VERTEX_LOCATION}/endpoints/openapi"
    )


def _vertex_access_token() -> str:
    """Use Application Default Credentials for Vertex's OpenAI-compatible endpoint."""
    try:
        from google.auth import default
        from google.auth.transport.requests import Request
    except ImportError as exc:  # pragma: no cover - exercised by installation guidance
        raise RuntimeError("Vertex AI support requires google-auth; run pip install -r requirements.txt") from exc
    credentials, _ = default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    credentials.refresh(Request())
    if not credentials.token:
        raise RuntimeError("could not obtain a Vertex AI access token from Application Default Credentials")
    return credentials.token


def _provider_model_name(model: str) -> str:
    """Vertex's OpenAI-compatible endpoint requires Google publisher model names."""
    if config.LLM_PROVIDER == "vertex" and not model.startswith("google/"):
        return f"google/{model}"
    return model


def usage_totals() -> dict:
    with _usage_lock:
        return dict(_usage_totals)


@contextmanager
def request_context(session_id: str | None = None):
    """Set request metadata for llm.chat() in this thread only.

    The eval harness uses this for OpenRouter sticky routing while preserving
    the existing chat_fn injection signatures used throughout tests.
    """
    previous = getattr(_request_context, "session_id", None)
    _request_context.session_id = session_id
    try:
        yield
    finally:
        _request_context.session_id = previous


def _extra_body_for_openrouter(model: str) -> dict:
    body: dict = {}
    if config.OPENROUTER_ZDR:
        # Route only to providers with Zero Data Retention. An account restricted to ZDR gets
        # a 404 without this whenever a model's first-choice provider retains data.
        body["provider"] = {"zdr": True}
    session_id = getattr(_request_context, "session_id", None)
    if session_id:
        body["session_id"] = session_id[:256]
    if config.OPENROUTER_PROMPT_CACHE and model.startswith("anthropic/"):
        cache_control = {"type": "ephemeral"}
        if config.OPENROUTER_CACHE_TTL == "1h":
            cache_control["ttl"] = "1h"
        body["cache_control"] = cache_control
    return body


def _usage_value(obj, key: str, default: int = 0) -> int:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default) or default
    return getattr(obj, key, default) or default


def _usage_from_response(resp_usage) -> dict:
    if not resp_usage:
        return {}
    prompt_details = _usage_value(resp_usage, "prompt_tokens_details", None)
    usage = {
        "prompt_tokens": _usage_value(resp_usage, "prompt_tokens"),
        "completion_tokens": _usage_value(resp_usage, "completion_tokens"),
        "total_tokens": _usage_value(resp_usage, "total_tokens"),
        "cached_tokens": _usage_value(prompt_details, "cached_tokens"),
        "cache_write_tokens": _usage_value(prompt_details, "cache_write_tokens"),
    }
    if not usage["total_tokens"]:
        usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
    return usage


def _record_usage(usage: dict) -> int:
    if not usage:
        return usage_totals().get("calls", 0)
    with _usage_lock:
        _usage_totals["calls"] = _usage_totals.get("calls", 0) + 1
        for key in ("prompt_tokens", "completion_tokens", "cached_tokens", "cache_write_tokens"):
            _usage_totals[key] = _usage_totals.get(key, 0) + usage.get(key, 0)
        return _usage_totals["calls"]


def _parse_tool_calls(msg) -> list[ToolCall]:
    return [
        ToolCall(
            id=tc.id,
            name=tc.function.name,
            arguments=json.loads(tc.function.arguments or "{}"),
            # Only load-bearing on the gemini-direct path (Gemini 3 thinking models'
            # thought_signature); a harmless no-op for other providers/models.
            extra_content=getattr(tc, "extra_content", None),
        )
        for tc in msg.tool_calls or []
    ]


def chat(
    messages: list[dict],
    tools: list[dict] | None = None,
    tool_choice: dict | str | None = None,
    model: str | None = None,
    temperature: float | None = None,
    response_format: dict | None = None,
    max_tokens: int | None = None,
) -> ChatResult:
    model = _provider_model_name(model or config.BOT_MODEL)
    if temperature is None:
        temperature = config.BOT_TEMPERATURE
    client = get_client()
    delay = config.LLM_RETRY_BASE_DELAY_SECONDS
    last_err: Exception | None = None

    create_kwargs = {"model": model, "messages": messages, "tools": tools, "temperature": temperature}
    if tool_choice is not None:
        create_kwargs["tool_choice"] = tool_choice
    if response_format is not None:
        create_kwargs["response_format"] = response_format
    if max_tokens is not None:
        create_kwargs["max_tokens"] = max_tokens
    if config.LLM_PROVIDER == "openrouter":
        create_kwargs["extra_body"] = _extra_body_for_openrouter(model)

    for attempt in range(config.LLM_MAX_RETRIES):
        _limiter.acquire()
        try:
            resp = client.chat.completions.create(**create_kwargs)
            try:
                tool_calls = _parse_tool_calls(resp.choices[0].message)
            except json.JSONDecodeError:
                # The model wrote tool arguments that are not valid JSON: retried below like a
                # malformed response body. The call was still billed, so count it.
                _record_usage(_usage_from_response(resp.usage))
                raise
            break
        except APIStatusError as e:
            if e.status_code not in (429, 500, 502, 503, 504) or attempt == config.LLM_MAX_RETRIES - 1:
                raise
            last_err = e
        except _RETRYABLE_EXCEPTIONS as e:
            if attempt == config.LLM_MAX_RETRIES - 1:
                raise
            last_err = e
        time.sleep(delay)
        delay *= 2
    else:
        raise last_err  # pragma: no cover - loop always breaks or raises above

    msg = resp.choices[0].message

    usage = _usage_from_response(resp.usage)
    cumulative_calls = _record_usage(usage)

    tqdm.write(
        f"[llm] provider={config.LLM_PROVIDER} model={model} prompt_version={config.PROMPT_VERSION} "
        f"tokens={usage.get('total_tokens', '?')} cached={usage.get('cached_tokens', 0)} "
        f"cache_write={usage.get('cache_write_tokens', 0)} cumulative_calls={cumulative_calls}"
    )

    return ChatResult(text=msg.content or "", tool_calls=tool_calls, usage=usage)
