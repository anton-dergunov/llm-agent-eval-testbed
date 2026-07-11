"""Prompt accessors backed by immutable, versioned YAML evaluation assets."""

import hashlib
from pathlib import Path

from . import config
from .eval_assets import load_prompt_asset


def _bot_asset() -> dict:
    return load_prompt_asset(config.PROMPT_VERSION)


def _user_asset() -> dict:
    return load_prompt_asset(config.USER_SIM_PROMPT_VERSION)


# Keep these module-level names for the runtime and existing callers. The
# loader validates the assets before a conversation can start.
SYSTEM_PROMPT = _bot_asset()["template"]
USER_AGENT_PROMPT_TEMPLATE = _user_asset()["template"]


def prompt_version() -> str:
    return config.PROMPT_VERSION


def prompt_provenance() -> dict[str, dict[str, str]]:
    bot = _bot_asset()
    user = _user_asset()
    return {
        "bot_prompt": {"id": bot["id"], "version": bot["version"], "content_hash": bot["content_hash"]},
        "user_simulator_prompt": {
            "id": user["id"],
            "version": user["version"],
            "content_hash": user["content_hash"],
        },
        # State hints are dynamic deterministic Python (they contain outcome and
        # verification state), so their executable builder is hashed alongside
        # the YAML templates. This prevents a prompt-version label alone from
        # hiding a changed hint implementation.
        "state_hint_builder": {
            "id": "src.agent.build_state_hint",
            "version": config.PROMPT_VERSION,
            "content_hash": hashlib.sha256(
                (Path(__file__).resolve().parent / "agent.py").read_bytes()
            ).hexdigest(),
        },
    }


# Emitted by the simulated-customer LLM (src/user_simulator.py) when it judges
# the conversation to be over. Never treated as a real customer message.
END_CONVERSATION_TOKEN = "<END_CONVERSATION>"
