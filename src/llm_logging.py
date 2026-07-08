"""Optional raw-call dumper for --dump-llm-calls (cli.py / simulate.py / eval_harness.py).

Wraps a chat_fn the same way bot_chat_fn/user_chat_fn/judge_chat_fn are already
injected throughout the codebase, so no change is needed to llm.chat() itself.
"""

import json
from dataclasses import asdict
from pathlib import Path
from typing import Callable

from . import llm


def wrap_chat_fn(chat_fn: Callable[..., "llm.ChatResult"], log_dir: Path, role: str) -> Callable[..., "llm.ChatResult"]:
    """Return a chat_fn that behaves like `chat_fn` but also writes one JSON file
    per call under `log_dir` (created lazily) with the request and ChatResult."""
    log_dir.mkdir(parents=True, exist_ok=True)
    counter = {"n": 0}

    def _wrapped(*args, **kwargs) -> "llm.ChatResult":
        result = chat_fn(*args, **kwargs)
        counter["n"] += 1
        messages = args[0] if args else kwargs.get("messages")
        payload = {
            "request": {"messages": messages, **{k: v for k, v in kwargs.items() if k != "messages"}},
            "response": asdict(result),
        }
        path = log_dir / f"{role}-{counter['n']:03d}.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False, default=str)
        return result

    return _wrapped
