"""Loads the record the bot is allowed to see.

INFO SPLIT (hard invariant): a CustomerRecord must never carry `truth` or
`user` (the scenario's simulated-customer briefing). Those exist only for
evaluation / the user-simulator and must never reach the bot's LLM. This
loader is the one place that reads raw scenario files, and it never copies
those two keys into a CustomerRecord, whatever the input shape.

Scenario data lives as one YAML file per scenario under scenarios/<flow>/,
not one big JSON array - see scenarios/freeze/*.yaml, scenarios/dispute/*.yaml.
Each file has exactly five top-level keys: id, flow, user, account, truth.
"""

import glob
import os
from copy import deepcopy
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Optional

import yaml

from . import config


@dataclass
class Transaction:
    transaction_id: str
    amount: float
    currency: str
    status: str  # "COMPLETED" | "PENDING"
    age_minutes: int
    recipient_known: bool
    recipient_prior: bool


@dataclass
class FeeEvent:
    fee_id: str
    amount: float
    currency: str
    description: str
    assessed_at: str
    policy_id: str
    status: str = "ASSESSED"


@dataclass
class Transfer:
    transfer_id: str
    amount: float
    currency: str
    status: str
    direction: str
    counterparty_name: str
    rail: str
    initiated_at: str
    status_reason: str = ""


@dataclass
class CustomerRecord:
    customer_id: str
    registered_name: str
    card_last4: str
    account_status: str
    raw: dict[str, Any]
    disputes_last_30d: int = 0
    pattern_flag: bool = False
    transaction: Optional[Transaction] = None
    transfer: Optional[Transfer] = None
    fee_events: list[FeeEvent] = field(default_factory=list)


def _iter_scenario_files():
    return sorted(glob.glob(str(config.SCENARIOS_DIR / "**" / "*.yaml"), recursive=True))


@lru_cache(maxsize=None)
def _parse_scenario_file(path: str, mtime_ns: int) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _load_scenario_file(path: str) -> dict:
    # Every lookup by id scans all files, so parse each one once. Callers get their own copy.
    return deepcopy(_parse_scenario_file(str(path), os.stat(path).st_mtime_ns))


def _find_scenario(scenario_id: str) -> dict:
    for path in _iter_scenario_files():
        data = _load_scenario_file(path)
        if data.get("id") == scenario_id:
            return data
    raise KeyError(f"scenario not found: {scenario_id}")


def _record_from_account(account: dict) -> CustomerRecord:
    tx_dict = account.get("transaction")
    transaction = Transaction(**tx_dict) if tx_dict else None
    transfer_dict = account.get("transfer")
    transfer = Transfer(**transfer_dict) if transfer_dict else None
    fee_events = [FeeEvent(**item) for item in account.get("fee_events", [])]

    return CustomerRecord(
        customer_id=account["customer_id"],
        registered_name=account["registered_name"],
        card_last4=str(account["card_last4"]),
        account_status=account["account_status"],
        raw=account,
        disputes_last_30d=account.get("disputes_last_30d", 0),
        pattern_flag=bool(account.get("pattern_flag", False)),
        transaction=transaction,
        transfer=transfer,
        fee_events=fee_events,
    )


def load_record(scenario_id: Optional[str] = None, path: Optional[str] = None) -> CustomerRecord:
    """Load a CustomerRecord either from the bundled scenario data (scenario_id)
    or from a standalone YAML/JSON file (path). The file may contain either a
    raw account record, or a full scenario object (in which case only its
    `account` block is used - `user`/`truth` are discarded even if present)."""
    if scenario_id and path:
        raise ValueError("pass only one of scenario_id or path")
    if not scenario_id and not path:
        raise ValueError("must pass scenario_id or path")

    if path:
        data = _load_scenario_file(path)
        account = data["account"] if "account" in data else data
        return _record_from_account(account)

    scenario = _find_scenario(scenario_id)
    return _record_from_account(scenario["account"])


def load_user_llm_data(scenario_id: str) -> dict:
    """Loads ONLY the `user` slice for a scenario - the fields the
    user-simulator LLM (src/user_simulator.py) is allowed to see: goal,
    persona, facts, hidden_agenda, openers. Never `account` or `truth` -
    this is the second sanctioned reader of scenario data, alongside
    load_record."""
    scenario = _find_scenario(scenario_id)
    return dict(scenario["user"])


def load_ground_truth(scenario_id: str) -> dict:
    """EVAL/JUDGE ONLY - the third sanctioned reader of scenario data. Must
    NEVER be imported by any runtime component the bot or the simulated
    customer go through (agent, decision, router, tools, state,
    verification, cli, simulate, user_simulator) - only by the eval harness
    (eval_harness.py, checks.py, judge.py). `truth` is the evaluation
    oracle; it must never influence what the bot or user-sim can see."""
    scenario = _find_scenario(scenario_id)
    return dict(scenario["truth"])


def load_flow(scenario_id: str) -> str:
    """EVAL-ONLY (alongside load_ground_truth): which flow/directory a
    scenario belongs to (freeze/dispute/knowledge/status/oos). Used to derive the
    expected intent for a scenario (see intent.FLOW_TO_INTENT) without a
    second hand-maintained map duplicating what the scenario data already
    encodes."""
    scenario = _find_scenario(scenario_id)
    return scenario["flow"]


def list_scenario_ids(flow: Optional[str] = None) -> list[str]:
    ids = []
    for path in _iter_scenario_files():
        data = _load_scenario_file(path)
        if flow is None or data.get("flow") == flow:
            ids.append(data["id"])
    return ids
