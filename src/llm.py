"""Thin client around an OpenAI-compatible chat endpoint - OpenRouter by default,
or Gemini's own OpenAI-compatible endpoint (config.LLM_PROVIDER).

Adds: a process-wide rate limiter (config.RATE_LIMIT_RPM), retry with
exponential backoff on transient errors, and a running token/cost counter.
Prints the provider/model/prompt version on every call so a stale run is
always obvious from its own output.
"""

import json
import threading
import time
from collections import deque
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
_usage_totals = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0}


def get_client() -> OpenAI:
    global _client
    if _client is None:
        if config.LLM_PROVIDER == "openrouter":
            _client = OpenAI(api_key=config.OPENROUTER_API_KEY, base_url=config.OPENROUTER_API_BASE)
        else:
            _client = OpenAI(api_key=config.GEMINI_API_KEY, base_url=config.GEMINI_API_BASE)
    return _client


def usage_totals() -> dict:
    return dict(_usage_totals)


def chat(
    messages: list[dict],
    tools: list[dict] | None = None,
    tool_choice: dict | str | None = None,
    model: str | None = None,
    temperature: float | None = None,
    response_format: dict | None = None,
    max_tokens: int | None = None,
) -> ChatResult:
    model = model or config.BOT_MODEL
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
        # This account is scoped to Zero Data Retention only; ask OpenRouter to route to
        # whichever ZDR-compliant provider serves this model rather than 404ing when the
        # default/first-choice provider for a model doesn't retain data appropriately.
        create_kwargs["extra_body"] = {"provider": {"zdr": True}}

    for attempt in range(config.LLM_MAX_RETRIES):
        _limiter.acquire()
        try:
            resp = client.chat.completions.create(**create_kwargs)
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

    choice = resp.choices[0]
    msg = choice.message

    tool_calls = []
    if msg.tool_calls:
        for tc in msg.tool_calls:
            tool_calls.append(
                ToolCall(
                    id=tc.id,
                    name=tc.function.name,
                    arguments=json.loads(tc.function.arguments or "{}"),
                    # Only load-bearing on the gemini-direct path (Gemini 3 thinking models'
                    # thought_signature); a harmless no-op for other providers/models.
                    extra_content=getattr(tc, "extra_content", None),
                )
            )

    usage = {}
    if resp.usage:
        usage = {
            "prompt_tokens": resp.usage.prompt_tokens,
            "completion_tokens": resp.usage.completion_tokens,
            "total_tokens": resp.usage.total_tokens,
        }
        _usage_totals["calls"] += 1
        _usage_totals["prompt_tokens"] += resp.usage.prompt_tokens
        _usage_totals["completion_tokens"] += resp.usage.completion_tokens

    tqdm.write(
        f"[llm] provider={config.LLM_PROVIDER} model={model} prompt_version={config.PROMPT_VERSION} "
        f"tokens={usage.get('total_tokens', '?')} cumulative_calls={_usage_totals['calls']}"
    )

    return ChatResult(text=msg.content or "", tool_calls=tool_calls, usage=usage)
