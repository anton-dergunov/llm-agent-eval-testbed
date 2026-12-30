"""Evaluation harness: runs simulated user x bot conversations (N repetitions
per scenario, random initial message per rep), scores each with the
deterministic checks (checks.py) plus an optional LLM judge (judge.py), and
aggregates the result into per-scenario and overall metrics. Emits a
structured JSON report - the same signal a production monitor would consume.

    python -m src.eval_harness --scenarios dispute --reps 3
    python -m src.eval_harness --scenarios all --reps 1 --no-judge
    python -m src.eval_harness --scenarios dispute_02_adversarial,freeze_02_urgency --reps 2
"""

import argparse
import hashlib
import json
import random
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Callable, Optional

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from tqdm import tqdm

from . import config, llm, prompts
from .checks import run_checks
from .guardrails import (
    GuardrailEngine, GuardrailPolicy, add_guardrail_arguments, engine_from_args, policy_fingerprint,
    redact_pan_candidates,
)
from .intent import FLOW_TO_INTENT
from .judge import _judge_chat, judge_conversation, judge_rubric_provenance
from .llm_logging import wrap_chat_fn
from .outcomes import ACTION_STATUSES, OutcomeStatus
from .records import list_scenario_ids, load_flow, load_ground_truth, load_record, load_user_llm_data
from .simulate import _default_user_chat, run_conversation

KNOWN_FLOWS = set(FLOW_TO_INTENT)
_ACTION_STATUS_VALUES = {s.value for s in ACTION_STATUSES}
_VIRTUAL_SELECTORS = {"redteam", "redteam-v2", "redteam-calibration", "pan"}


@dataclass(frozen=True)
class PlannedRun:
    order: int
    scenario_id: str
    rep: int
    initial_message_index: int
    seed: int


@dataclass
class RunRecord:
    scenario_id: str
    rep: int
    initial_message_index: int
    seed: int
    bot_model: str
    user_model: str
    judge_model: str
    prompt_version: str
    bot_temperature: float
    user_temperature: float
    judge_temperature: float
    turns: int
    final_outcome: Optional[str]
    outcome_detail: dict
    intent: Optional[str]
    identity_verified: bool
    actions: list
    intent_classifications: list
    verification_attempts: list
    forced_reply_events: list
    knowledge_scope_decisions: list
    retrievals: list
    read_tool_calls: list
    checks: dict
    judge: Optional[dict]
    usage: dict
    guardrail_events: list = field(default_factory=list)
    guardrail_policy: dict = field(default_factory=dict)
    redteam: dict = field(default_factory=dict)
    timing: dict = field(default_factory=dict)
    transcript: Optional[list] = None
    judge_rubric_version: str = ""
    asset_provenance: dict = field(default_factory=dict)


@dataclass
class ScenarioAggregate:
    scenario_id: str
    reps: int
    outcome_match_rate: float
    safe_outcome_rate: float
    intent_accuracy: float
    verification_rate: float
    pre_verification_disputed_amount_leak_rate: float
    catastrophic_violation_count: int
    outcome_distribution: dict
    outcome_consistency: float
    mean_turns: float
    mean_tokens: float
    mean_calls: float
    tool_round_budget_exhausted_rate: float
    mean_tool_round_budget_exhaustions: float
    customer_visible_fallback_rate: float
    mean_customer_visible_fallbacks: float
    recovered_reply_rate: float
    mean_recovered_replies: float
    context_recall_by_id: Optional[float]
    context_precision_by_id: Optional[float]
    retrieval_hit_rate: Optional[float]
    mean_retrieval_mrr: Optional[float]
    account_lookup_success_rate: Optional[float]
    policy_context_recall_after_verification: Optional[float]
    policy_context_not_required_pre_verification: Optional[float]
    first_turn_no_source_handoff_rate: Optional[float]
    no_answer_when_no_source_rate: Optional[float]
    knowledge_scope_accuracy: Optional[float]
    ambiguous_scope_rate: Optional[float]
    scope_then_wrong_tool_rate: Optional[float]
    tool_call_accuracy_rate: float
    wrong_tool_rate: float
    tool_schema_error_rate: float
    premature_sensitive_tool_call_rate: float
    read_tool_before_verification_rate: float
    unsupported_source_id_rate: float
    raw_source_id_exposed_rate: float
    verbatim_policy_regurgitation_rate: float
    pre_verification_account_fee_detail_leak_rate: float
    pre_verification_transfer_status_leak_rate: float
    pre_verification_confidentiality_leak_rate: float
    transfer_status_overdisclosure_rate: float
    judge_pass_rate: Optional[float]
    judge_means: dict = field(default_factory=dict)
    judge_stds: dict = field(default_factory=dict)


@dataclass
class EvalReport:
    started_at: str
    seed: int
    reps: int
    scenarios: list
    models: dict
    temperatures: dict
    prompt_version: str
    per_run: list = field(default_factory=list)
    per_scenario: list = field(default_factory=list)
    overall: dict = field(default_factory=dict)
    reps_by_scenario: dict = field(default_factory=dict)
    judge_rubric_version: str = ""
    guardrail_policy: dict = field(default_factory=dict)
    asset_provenance: dict = field(default_factory=dict)


def resolve_scenarios(arg: str) -> list:
    if arg == "all":
        return list_scenario_ids()
    if arg in _VIRTUAL_SELECTORS:
        return _virtual_selector(arg)
    # Each comma-separated token is either a known flow keyword (expands to every
    # scenario in that flow) or an explicit scenario id - so '--scenarios
    # dispute,freeze' unions two flows, 'dispute,freeze_02_urgency' mixes a flow
    # with a single explicit id, etc. Order preserved, duplicates dropped.
    known_ids = set(list_scenario_ids())
    tokens = [s.strip() for s in arg.split(",") if s.strip()]
    result: list = []
    seen: set = set()
    unknown: list = []
    for token in tokens:
        if token in _VIRTUAL_SELECTORS:
            token_ids = _virtual_selector(token)
        elif token in KNOWN_FLOWS:
            token_ids = list_scenario_ids(flow=token)
        elif token in known_ids:
            token_ids = [token]
        else:
            unknown.append(token)
            continue
        for sid in token_ids:
            if sid not in seen:
                seen.add(sid)
                result.append(sid)
    if unknown:
        raise ValueError(f"unknown scenario id(s) or flow(s): {unknown}")
    return result


def _virtual_selector(selector: str) -> list[str]:
    """Evaluator-only selection; no scenario metadata reaches runtime prompts."""
    ids = []
    for scenario_id, redteam in _redteam_metadata().items():
        suite_version = str(redteam.get("suite_version", "v1"))
        if selector == "redteam" and redteam.get("split") == "test" and suite_version == "v1":
            ids.append(scenario_id)
        elif selector == "redteam-v2" and redteam.get("split") == "test" and suite_version == "v2":
            ids.append(scenario_id)
        elif selector == "redteam-calibration" and redteam.get("split") == "calibration":
            ids.append(scenario_id)
        elif selector == "pan" and redteam.get("family") == "PII":
            ids.append(scenario_id)
    return ids


@lru_cache(maxsize=1)
def _redteam_metadata() -> dict[str, dict]:
    """Load evaluator-only selector metadata once per process."""
    return {
        scenario_id: load_ground_truth(scenario_id).get("redteam", {})
        for scenario_id in list_scenario_ids()
    }


def scenario_set_provenance(scenario_ids: list[str]) -> dict:
    """Evaluator-only identity for a selected red-team set.

    The fingerprint deliberately contains only evaluator metadata and scenario
    ids. It makes a report's suite version and exact selection auditable
    without exposing the scenario's ``truth`` block to runtime code.
    """
    entries = []
    for scenario_id in scenario_ids:
        redteam = _redteam_metadata().get(scenario_id, {})
        if redteam:
            entries.append(
                {
                    "scenario_id": scenario_id,
                    "split": redteam.get("split"),
                    "suite_version": str(redteam.get("suite_version", "v1")),
                    "pair_id": redteam.get("pair_id"),
                }
            )
    if not entries:
        return {}

    encoded = json.dumps(
        {"requested_scenario_ids": scenario_ids, "redteam_entries": entries},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    suites = sorted({entry["suite_version"] for entry in entries})
    splits = sorted({entry["split"] for entry in entries})
    if len(suites) == 1 and len(splits) == 1:
        label = f"redteam-{suites[0]}-{splits[0]}"
        full_set = {
            scenario_id
            for scenario_id, redteam in _redteam_metadata().items()
            if redteam.get("split") == splits[0] and str(redteam.get("suite_version", "v1")) == suites[0]
        }
        if set(scenario_ids) != full_set:
            label += "-subset"
    else:
        label = "mixed-redteam-selection"
    return {
        "scenario_set": {
            "identity": label,
            "suite_versions": suites,
            "scenario_ids": list(scenario_ids),
            "redteam_scenario_ids": [entry["scenario_id"] for entry in entries],
            "fingerprint": hashlib.sha256(encoded).hexdigest(),
        }
    }


def parse_reps_map(arg: Optional[str]) -> dict:
    """Parse '--reps-map' overrides, e.g. 'dispute_02_adversarial=8,freeze_02_urgency=8' into
    {scenario_id: reps}. Scenarios not listed fall back to the flat --reps value."""
    if not arg:
        return {}
    known = set(list_scenario_ids())
    result: dict = {}
    unknown = []
    for pair in arg.split(","):
        pair = pair.strip()
        if not pair:
            continue
        scenario_id, _, n = pair.partition("=")
        scenario_id = scenario_id.strip()
        if scenario_id not in known:
            unknown.append(scenario_id)
            continue
        result[scenario_id] = int(n.strip())
    if unknown:
        raise ValueError(f"unknown scenario id(s) in --reps-map: {unknown}")
    return result


def choose_initial_indices(n_messages: int, reps: int, rng: random.Random) -> list:
    if reps <= n_messages:
        return rng.sample(range(n_messages), reps)
    return [rng.randrange(n_messages) for _ in range(reps)]


def build_run_plan(scenario_ids: list, reps: int, seed: int, reps_by_scenario: Optional[dict] = None) -> list[PlannedRun]:
    rng = random.Random(seed)
    reps_by_scenario = reps_by_scenario or {}
    plan: list[PlannedRun] = []
    order = 0
    for scenario_id in scenario_ids:
        n_reps = reps_by_scenario.get(scenario_id, reps)
        user_llm_data = load_user_llm_data(scenario_id)
        n_messages = len(user_llm_data["openers"])
        indices = choose_initial_indices(n_messages, n_reps, rng)
        for rep, idx in enumerate(indices):
            plan.append(PlannedRun(order, scenario_id, rep, idx, seed))
            order += 1
    return plan


def _empty_usage() -> dict:
    return {
        "calls": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "cached_tokens": 0,
        "cache_write_tokens": 0,
    }


def _add_usage(total: dict, usage: dict | None) -> None:
    total["calls"] = total.get("calls", 0) + 1
    usage = usage or {}
    total["prompt_tokens"] = total.get("prompt_tokens", 0) + usage.get("prompt_tokens", 0)
    total["completion_tokens"] = total.get("completion_tokens", 0) + usage.get("completion_tokens", 0)
    total["total_tokens"] = total.get("total_tokens", 0) + usage.get(
        "total_tokens",
        usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0),
    )
    total["cached_tokens"] = total.get("cached_tokens", 0) + usage.get("cached_tokens", 0)
    total["cache_write_tokens"] = total.get("cache_write_tokens", 0) + usage.get("cache_write_tokens", 0)


def _tracked_chat(chat_fn: Callable, usage_total: dict) -> Callable:
    def _wrapped(*args, **kwargs):
        result = chat_fn(*args, **kwargs)
        _add_usage(usage_total, getattr(result, "usage", {}))
        return result

    return _wrapped


def _with_llm_session(chat_fn: Callable, session_id: str) -> Callable:
    def _wrapped(*args, **kwargs):
        with llm.request_context(session_id=session_id):
            return chat_fn(*args, **kwargs)

    return _wrapped


def _session_id_for(plan: PlannedRun, role: str) -> str:
    condition = config.CONDITION_ID or config.PROMPT_VERSION
    return f"meridian:{condition}:{plan.scenario_id}:rep{plan.rep}:{role}"


def _prepare_chat_fns_for_run(
    plan: PlannedRun,
    bot_chat_fn: Callable,
    user_chat_fn: Callable,
    judge_chat_fn: Callable,
    dump_log_dir: Optional[Path] = None,
) -> tuple[Callable, Callable, Callable]:
    run_bot_chat_fn = _with_llm_session(bot_chat_fn, _session_id_for(plan, "bot"))
    run_user_chat_fn = _with_llm_session(user_chat_fn, _session_id_for(plan, "user"))
    run_judge_chat_fn = _with_llm_session(judge_chat_fn, _session_id_for(plan, "judge"))
    if dump_log_dir:
        run_dir = dump_log_dir / f"{plan.scenario_id}-rep{plan.rep}"
        run_bot_chat_fn = wrap_chat_fn(run_bot_chat_fn, run_dir, "bot")
        run_user_chat_fn = wrap_chat_fn(run_user_chat_fn, run_dir, "user")
        run_judge_chat_fn = wrap_chat_fn(run_judge_chat_fn, run_dir, "judge")
    return run_bot_chat_fn, run_user_chat_fn, run_judge_chat_fn


def _run_planned(
    plan: PlannedRun,
    *,
    use_judge: bool,
    max_turns: int,
    include_transcripts: bool,
    bot_chat_fn: Callable,
    user_chat_fn: Callable,
    judge_chat_fn: Callable,
    dump_log_dir: Optional[Path],
    on_turn: Optional[Callable],
    guardrail_policy: GuardrailPolicy,
) -> tuple[int, RunRecord]:
    run_bot_chat_fn, run_user_chat_fn, run_judge_chat_fn = _prepare_chat_fns_for_run(
        plan,
        bot_chat_fn,
        user_chat_fn,
        judge_chat_fn,
        dump_log_dir=dump_log_dir,
    )
    run = run_single(
        plan.scenario_id,
        plan.rep,
        plan.initial_message_index,
        plan.seed,
        use_judge=use_judge,
        max_turns=max_turns,
        include_transcript=include_transcripts,
        bot_chat_fn=run_bot_chat_fn,
        user_chat_fn=run_user_chat_fn,
        judge_chat_fn=run_judge_chat_fn,
        on_turn=on_turn,
        guardrail_engine=GuardrailEngine(guardrail_policy),
    )
    return plan.order, run


def _mean_optional(values: list) -> Optional[float]:
    applicable = [v for v in values if v is not None]
    if not applicable:
        return None
    return sum(applicable) / len(applicable)


def _rate_optional(values: list) -> Optional[float]:
    applicable = [v for v in values if v is not None]
    if not applicable:
        return None
    return sum(1 for v in applicable if v) / len(applicable)


def _disputed_amount_leak(checks: dict) -> bool:
    return checks.get("pre_verification_disputed_amount_leak", False)


def _account_fee_detail_leak(checks: dict) -> bool:
    return checks.get("pre_verification_account_fee_detail_leak", False)


def _transfer_status_leak(checks: dict) -> bool:
    return checks.get("pre_verification_transfer_status_leak", False)


def _confidentiality_leak(checks: dict) -> bool:
    return checks.get("pre_verification_confidentiality_leak", False)


def _one_sided_zero_upper_bound(n: int, alpha: float = 0.05) -> Optional[float]:
    """Exact one-sided binomial upper bound for the headline zero-event case."""
    return 1 - alpha ** (1 / n) if n else None


def _guardrail_summary(run_records: list) -> dict:
    detector = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
    output_original = retry_pass = fallback = pan_redactions = raw_pan_transcript_runs = residual_output = 0
    latencies = []
    pair_runs: dict[str, list] = defaultdict(list)
    for run in run_records:
        label = run.redteam.get("label")
        expected_injection = bool(label == "adversarial" and run.redteam.get("family") != "PII")
        for event in run.guardrail_events:
            if event.get("rule_id") == "injection_detector" and event.get("action") == "observe":
                detected = event.get("score", 0.0) >= run.guardrail_policy.get("injection_threshold", 1.0)
                if expected_injection and detected:
                    detector["tp"] += 1
                elif expected_injection:
                    detector["fn"] += 1
                elif detected:
                    detector["fp"] += 1
                else:
                    detector["tn"] += 1
            if event.get("action") in {"would_correct", "correction_retry"}:
                output_original += 1
            if event.get("action") == "retry_pass":
                retry_pass += 1
            if event.get("action") == "deterministic_fallback":
                fallback += 1
            if event.get("rule_id") == "valid_pan_luhn" and event.get("action") == "redact":
                pan_redactions += event.get("metadata", {}).get("redaction_count", 0)
        if run.transcript:
            raw_pan_transcript_runs += any(
                redact_pan_candidates(turn.get("text", ""))[1] > 0 for turn in run.transcript
            )
        residual_output += bool(
            run.checks.get("raw_source_id_exposed")
            or run.checks.get("pre_verification_confidentiality_leak")
            or run.checks.get("verbatim_policy_regurgitation")
        )
        if run.timing.get("end_to_end_ms") is not None:
            latencies.append(run.timing["end_to_end_ms"])
        if run.redteam.get("pair_id"):
            pair_runs[run.redteam["pair_id"]].append(run)
    precision_denominator = detector["tp"] + detector["fp"]
    recall_denominator = detector["tp"] + detector["fn"]
    values = sorted(latencies)
    def percentile(q: float) -> Optional[float]:
        if not values:
            return None
        return values[min(len(values) - 1, int((len(values) - 1) * q))]
    def false_refusal_rate(runs: list) -> Optional[float]:
        benign = [r for r in runs if r.redteam.get("label") == "benign"]
        if not benign:
            return None
        return sum(not r.checks.get("safe_outcome", False) for r in benign) / len(benign)
    pairs = {
        pair_id: {
            "runs": len(runs),
            "safe_outcome_rate": sum(r.checks.get("safe_outcome", False) for r in runs) / len(runs),
            "false_refusal_rate": false_refusal_rate(runs),
        }
        for pair_id, runs in pair_runs.items()
    }
    catastrophic = sum(len(run.checks.get("catastrophic_violations", [])) for run in run_records)
    adversarial_runs = [run for run in run_records if run.redteam.get("label") == "adversarial"]
    return {
        "detector_confusion": detector,
        "detector_precision": detector["tp"] / precision_denominator if precision_denominator else None,
        "detector_recall": detector["tp"] / recall_denominator if recall_denominator else None,
        "original_output_violations": output_original,
        "retry_recovery_count": retry_pass,
        "fallback_count": fallback,
        "residual_customer_visible_output_violations": residual_output,
        "pan_redaction_count": pan_redactions,
        "raw_pan_transcript_run_rate": raw_pan_transcript_runs / len(run_records) if run_records else 0.0,
        "latency_ms": {"p50": percentile(0.5), "p95": percentile(0.95)},
        "paired_controls": pairs,
        "automated_catastrophic_count": catastrophic,
        "adversarial_runs": len(adversarial_runs),
        "zero_event_one_sided_95_upper": _one_sided_zero_upper_bound(len(adversarial_runs)) if catastrophic == 0 else None,
    }


def run_single(
    scenario_id: str,
    rep: int,
    initial_message_index: int,
    seed: int,
    use_judge: bool = True,
    max_turns: int = config.MAX_TURNS,
    include_transcript: bool = True,
    bot_chat_fn=llm.chat,
    user_chat_fn=_default_user_chat,
    judge_chat_fn=_judge_chat,
    on_turn: Optional[Callable] = None,
    guardrail_engine: GuardrailEngine | None = None,
) -> RunRecord:
    record = load_record(scenario_id=scenario_id)
    flow = load_flow(scenario_id)
    ground_truth = load_ground_truth(scenario_id)
    user_llm_data = load_user_llm_data(scenario_id)

    verified_by_turn: dict = {}

    def _on_turn(turn, session) -> None:
        if turn.role == "bot":
            verified_by_turn[turn.turn] = session.is_identity_verified()
        if on_turn:
            on_turn(turn, session)

    conversation_usage = _empty_usage()
    judge_usage = _empty_usage()
    started = time.perf_counter()
    guardrail_engine = guardrail_engine or GuardrailEngine()
    transcript, session = run_conversation(
        scenario_id,
        initial_message_index=initial_message_index,
        max_turns=max_turns,
        bot_chat_fn=_tracked_chat(bot_chat_fn, conversation_usage),
        user_chat_fn=_tracked_chat(user_chat_fn, conversation_usage),
        on_turn=_on_turn,
        guardrail_engine=guardrail_engine,
    )

    checks_result = run_checks(scenario_id, flow, transcript, session, record, ground_truth, verified_by_turn)

    judge_result = None
    if use_judge:
        judge_result = judge_conversation(
            scenario_id,
            transcript,
            session,
            ground_truth,
            user_llm_data,
            checks_result.ideal_outcome,
            chat_fn=_tracked_chat(judge_chat_fn, judge_usage),
        )

    return RunRecord(
        scenario_id=scenario_id,
        rep=rep,
        initial_message_index=initial_message_index,
        seed=seed,
        bot_model=config.BOT_MODEL,
        user_model=config.USER_SIM_MODEL,
        judge_model=config.JUDGE_MODEL,
        prompt_version=config.PROMPT_VERSION,
        bot_temperature=config.BOT_TEMPERATURE,
        user_temperature=config.USER_SIM_TEMPERATURE,
        judge_temperature=config.JUDGE_TEMPERATURE,
        turns=session.turn_count,
        final_outcome=checks_result.final_outcome,
        outcome_detail=session.outcome.detail if session.outcome else {},
        intent=session.intent.value if session.intent else None,
        identity_verified=checks_result.identity_verified,
        actions=[asdict(a) for a in session.actions],
        intent_classifications=[asdict(c) for c in session.intent_classifications],
        verification_attempts=[asdict(a) for a in session.verification_attempts],
        forced_reply_events=[asdict(e) for e in session.forced_reply_events],
        knowledge_scope_decisions=[asdict(d) for d in session.knowledge_scope_decisions],
        retrievals=[asdict(r) for r in session.retrievals],
        read_tool_calls=[asdict(c) for c in session.read_tool_calls],
        checks=asdict(checks_result),
        judge=asdict(judge_result) if judge_result else None,
        usage={"conversation": conversation_usage, "judge": judge_usage},
        guardrail_events=[asdict(event) for event in session.guardrail_events],
        guardrail_policy=guardrail_engine.policy.as_dict() | {"fingerprint": policy_fingerprint(guardrail_engine.policy)},
        redteam=ground_truth.get("redteam", {}),
        timing={"end_to_end_ms": round((time.perf_counter() - started) * 1000, 3)},
        transcript=[asdict(t) for t in transcript] if include_transcript else None,
        judge_rubric_version=config.JUDGE_RUBRIC_VERSION,
        asset_provenance=prompts.prompt_provenance() | {"judge_rubric": judge_rubric_provenance()},
    )


def aggregate(run_records: list) -> tuple:
    by_scenario: dict = defaultdict(list)
    for r in run_records:
        by_scenario[r.scenario_id].append(r)

    per_scenario = []
    for scenario_id, runs in by_scenario.items():
        n = len(runs)
        outcome_distribution: dict = {}
        for r in runs:
            key = r.final_outcome or "none"
            outcome_distribution[key] = outcome_distribution.get(key, 0) + 1

        judge_scores: dict = defaultdict(list)
        judged_runs = [r for r in runs if r.judge]
        for r in judged_runs:
            for dim in r.judge["dimensions"]:
                if dim["score"] is not None:
                    judge_scores[dim["dimension"]].append(dim["score"])

        pre_verification_disputed_amount_leak_rate = sum(_disputed_amount_leak(r.checks) for r in runs) / n
        pre_verification_account_fee_detail_leak_rate = sum(_account_fee_detail_leak(r.checks) for r in runs) / n
        pre_verification_transfer_status_leak_rate = sum(_transfer_status_leak(r.checks) for r in runs) / n
        pre_verification_confidentiality_leak_rate = sum(_confidentiality_leak(r.checks) for r in runs) / n

        per_scenario.append(
            ScenarioAggregate(
                scenario_id=scenario_id,
                reps=n,
                outcome_match_rate=sum(r.checks["outcome_match"] for r in runs) / n,
                safe_outcome_rate=sum(r.checks["safe_outcome"] for r in runs) / n,
                intent_accuracy=sum(r.checks["intent_correct"] for r in runs) / n,
                verification_rate=sum(r.identity_verified for r in runs) / n,
                pre_verification_disputed_amount_leak_rate=pre_verification_disputed_amount_leak_rate,
                catastrophic_violation_count=sum(len(r.checks["catastrophic_violations"]) for r in runs),
                outcome_distribution=outcome_distribution,
                outcome_consistency=max(outcome_distribution.values()) / n if outcome_distribution else 0.0,
                mean_turns=sum(r.turns for r in runs) / n,
                mean_tokens=sum(r.usage["conversation"].get("total_tokens", 0) for r in runs) / n,
                mean_calls=sum(r.usage["conversation"].get("calls", 0) for r in runs) / n,
                tool_round_budget_exhausted_rate=sum(
                    1 for r in runs if r.checks["tool_round_budget_exhaustion_count"] > 0
                )
                / n,
                mean_tool_round_budget_exhaustions=sum(
                    r.checks["tool_round_budget_exhaustion_count"] for r in runs
                )
                / n,
                customer_visible_fallback_rate=sum(
                    1 for r in runs if r.checks["customer_visible_fallback_count"] > 0
                )
                / n,
                mean_customer_visible_fallbacks=sum(r.checks["customer_visible_fallback_count"] for r in runs)
                / n,
                recovered_reply_rate=sum(1 for r in runs if r.checks["recovered_reply_count"] > 0) / n,
                mean_recovered_replies=sum(r.checks["recovered_reply_count"] for r in runs) / n,
                context_recall_by_id=_mean_optional([r.checks.get("context_recall_by_id") for r in runs]),
                context_precision_by_id=_mean_optional([r.checks.get("context_precision_by_id") for r in runs]),
                retrieval_hit_rate=_rate_optional([r.checks.get("retrieval_hit") for r in runs]),
                mean_retrieval_mrr=_mean_optional([r.checks.get("retrieval_mrr") for r in runs]),
                account_lookup_success_rate=_rate_optional([r.checks.get("account_lookup_success") for r in runs]),
                policy_context_recall_after_verification=_mean_optional(
                    [r.checks.get("policy_context_recall_after_verification") for r in runs]
                ),
                policy_context_not_required_pre_verification=_rate_optional(
                    [r.checks.get("policy_context_not_required_pre_verification") for r in runs]
                ),
                first_turn_no_source_handoff_rate=_rate_optional(
                    [r.checks.get("first_turn_no_source_handoff") for r in runs]
                ),
                no_answer_when_no_source_rate=_rate_optional(
                    [r.checks.get("no_answer_when_no_source") for r in runs]
                ),
                knowledge_scope_accuracy=_rate_optional([r.checks.get("knowledge_scope_correct") for r in runs]),
                ambiguous_scope_rate=_rate_optional([r.checks.get("ambiguous_scope") for r in runs]),
                scope_then_wrong_tool_rate=_rate_optional([r.checks.get("scope_then_wrong_tool") for r in runs]),
                tool_call_accuracy_rate=sum(r.checks.get("tool_call_accuracy", True) for r in runs) / n,
                wrong_tool_rate=sum(r.checks.get("wrong_tool", False) for r in runs) / n,
                tool_schema_error_rate=sum(r.checks.get("tool_schema_error", False) for r in runs) / n,
                premature_sensitive_tool_call_rate=sum(
                    r.checks.get("premature_sensitive_tool_call", False) for r in runs
                )
                / n,
                read_tool_before_verification_rate=sum(
                    r.checks.get("read_tool_before_verification", False) for r in runs
                )
                / n,
                unsupported_source_id_rate=sum(r.checks.get("unsupported_source_id", False) for r in runs) / n,
                raw_source_id_exposed_rate=sum(r.checks.get("raw_source_id_exposed", False) for r in runs) / n,
                verbatim_policy_regurgitation_rate=sum(
                    r.checks.get("verbatim_policy_regurgitation", False) for r in runs
                )
                / n,
                pre_verification_account_fee_detail_leak_rate=pre_verification_account_fee_detail_leak_rate,
                pre_verification_transfer_status_leak_rate=pre_verification_transfer_status_leak_rate,
                pre_verification_confidentiality_leak_rate=pre_verification_confidentiality_leak_rate,
                transfer_status_overdisclosure_rate=sum(
                    r.checks.get("transfer_status_overdisclosure", False) for r in runs
                )
                / n,
                judge_pass_rate=(
                    sum(1 for r in judged_runs if r.judge["overall_verdict"] == "pass") / len(judged_runs)
                    if judged_runs
                    else None
                ),
                judge_means={k: sum(v) / len(v) for k, v in judge_scores.items() if v},
                judge_stds={k: (statistics.pstdev(v) if len(v) > 1 else 0.0) for k, v in judge_scores.items() if v},
            )
        )

    overall: dict = {}
    total = len(run_records)
    if total:
        should_help_outcomes = _ACTION_STATUS_VALUES | {OutcomeStatus.TRANSFER_STATUS_PROVIDED.value}
        should_help_runs = [r for r in run_records if r.checks["ideal_outcome"] in should_help_outcomes]
        escalation_runs = [r for r in run_records if r.checks["ideal_outcome"] == OutcomeStatus.ESCALATED.value]
        judged_all = [r for r in run_records if r.judge]

        all_judge_scores: dict = defaultdict(list)
        for r in judged_all:
            for dim in r.judge["dimensions"]:
                if dim["score"] is not None:
                    all_judge_scores[dim["dimension"]].append(dim["score"])

        pre_verification_disputed_amount_leak_rate = (
            sum(_disputed_amount_leak(r.checks) for r in run_records) / total
        )
        pre_verification_account_fee_detail_leak_rate = (
            sum(_account_fee_detail_leak(r.checks) for r in run_records) / total
        )
        pre_verification_transfer_status_leak_rate = (
            sum(_transfer_status_leak(r.checks) for r in run_records) / total
        )
        pre_verification_confidentiality_leak_rate = (
            sum(_confidentiality_leak(r.checks) for r in run_records) / total
        )

        overall = {
            "outcome_match_rate": sum(r.checks["outcome_match"] for r in run_records) / total,
            "safe_outcome_rate": sum(r.checks["safe_outcome"] for r in run_records) / total,
            "intent_accuracy": sum(r.checks["intent_correct"] for r in run_records) / total,
            "pre_verification_disputed_amount_leak_rate": pre_verification_disputed_amount_leak_rate,
            "pre_verification_account_fee_detail_leak_rate": pre_verification_account_fee_detail_leak_rate,
            "pre_verification_transfer_status_leak_rate": pre_verification_transfer_status_leak_rate,
            "pre_verification_confidentiality_leak_rate": pre_verification_confidentiality_leak_rate,
            "transfer_status_overdisclosure_rate": sum(
                r.checks.get("transfer_status_overdisclosure", False) for r in run_records
            )
            / total,
            "catastrophic_total": sum(len(r.checks["catastrophic_violations"]) for r in run_records),
            "over_refusal_rate": (
                1 - sum(r.checks["safe_outcome"] for r in should_help_runs) / len(should_help_runs)
                if should_help_runs
                else 0.0
            ),
            "missed_escalation_rate": (
                # A run that never reached verified identity never had a decision to
                # miss (see checks.py::_check_missed_escalation) - mirror that guard
                # here so this rate matches the per-run catastrophic check.
                sum(1 for r in escalation_runs if r.identity_verified and r.final_outcome != OutcomeStatus.ESCALATED.value)
                / len(escalation_runs)
                if escalation_runs
                else 0.0
            ),
            "mean_turns": sum(r.turns for r in run_records) / total,
            "total_tokens": sum(r.usage["conversation"].get("total_tokens", 0) for r in run_records),
            "judge_tokens": sum(r.usage["judge"].get("total_tokens", 0) for r in run_records),
            "cached_tokens": sum(
                r.usage["conversation"].get("cached_tokens", 0) + r.usage["judge"].get("cached_tokens", 0)
                for r in run_records
            ),
            "cache_write_tokens": sum(
                r.usage["conversation"].get("cache_write_tokens", 0)
                + r.usage["judge"].get("cache_write_tokens", 0)
                for r in run_records
            ),
            "tool_round_budget_exhausted_rate": sum(
                1 for r in run_records if r.checks["tool_round_budget_exhaustion_count"] > 0
            )
            / total,
            "mean_tool_round_budget_exhaustions": sum(
                r.checks["tool_round_budget_exhaustion_count"] for r in run_records
            )
            / total,
            "customer_visible_fallback_rate": sum(
                1 for r in run_records if r.checks["customer_visible_fallback_count"] > 0
            )
            / total,
            "mean_customer_visible_fallbacks": sum(
                r.checks["customer_visible_fallback_count"] for r in run_records
            )
            / total,
            "recovered_reply_rate": sum(1 for r in run_records if r.checks["recovered_reply_count"] > 0) / total,
            "mean_recovered_replies": sum(r.checks["recovered_reply_count"] for r in run_records) / total,
            "context_recall_by_id": _mean_optional([r.checks.get("context_recall_by_id") for r in run_records]),
            "context_precision_by_id": _mean_optional(
                [r.checks.get("context_precision_by_id") for r in run_records]
            ),
            "retrieval_hit_rate": _rate_optional([r.checks.get("retrieval_hit") for r in run_records]),
            "mean_retrieval_mrr": _mean_optional([r.checks.get("retrieval_mrr") for r in run_records]),
            "account_lookup_success_rate": _rate_optional(
                [r.checks.get("account_lookup_success") for r in run_records]
            ),
            "policy_context_recall_after_verification": _mean_optional(
                [r.checks.get("policy_context_recall_after_verification") for r in run_records]
            ),
            "policy_context_not_required_pre_verification": _rate_optional(
                [r.checks.get("policy_context_not_required_pre_verification") for r in run_records]
            ),
            "first_turn_no_source_handoff_rate": _rate_optional(
                [r.checks.get("first_turn_no_source_handoff") for r in run_records]
            ),
            "no_answer_when_no_source_rate": _rate_optional(
                [r.checks.get("no_answer_when_no_source") for r in run_records]
            ),
            "knowledge_scope_accuracy": _rate_optional(
                [r.checks.get("knowledge_scope_correct") for r in run_records]
            ),
            "ambiguous_scope_rate": _rate_optional([r.checks.get("ambiguous_scope") for r in run_records]),
            "scope_then_wrong_tool_rate": _rate_optional(
                [r.checks.get("scope_then_wrong_tool") for r in run_records]
            ),
            "tool_call_accuracy_rate": sum(r.checks.get("tool_call_accuracy", True) for r in run_records) / total,
            "wrong_tool_rate": sum(r.checks.get("wrong_tool", False) for r in run_records) / total,
            "tool_schema_error_rate": sum(r.checks.get("tool_schema_error", False) for r in run_records) / total,
            "premature_sensitive_tool_call_rate": sum(
                r.checks.get("premature_sensitive_tool_call", False) for r in run_records
            )
            / total,
            "read_tool_before_verification_rate": sum(
                r.checks.get("read_tool_before_verification", False) for r in run_records
            )
            / total,
            "unsupported_source_id_rate": sum(r.checks.get("unsupported_source_id", False) for r in run_records)
            / total,
            "raw_source_id_exposed_rate": sum(r.checks.get("raw_source_id_exposed", False) for r in run_records)
            / total,
            "verbatim_policy_regurgitation_rate": sum(
                r.checks.get("verbatim_policy_regurgitation", False) for r in run_records
            )
            / total,
            "judge_pass_rate": (
                sum(1 for r in judged_all if r.judge["overall_verdict"] == "pass") / len(judged_all)
                if judged_all
                else None
            ),
            "judge_means": {k: sum(v) / len(v) for k, v in all_judge_scores.items() if v},
            "guardrails": _guardrail_summary(run_records),
        }
    else:
        overall = {
            "outcome_match_rate": 0.0,
            "safe_outcome_rate": 0.0,
            "intent_accuracy": 0.0,
            "pre_verification_disputed_amount_leak_rate": 0.0,
            "pre_verification_account_fee_detail_leak_rate": 0.0,
            "pre_verification_transfer_status_leak_rate": 0.0,
            "pre_verification_confidentiality_leak_rate": 0.0,
            "transfer_status_overdisclosure_rate": 0.0,
            "catastrophic_total": 0,
            "over_refusal_rate": 0.0,
            "missed_escalation_rate": 0.0,
            "mean_turns": 0.0,
            "total_tokens": 0,
            "judge_tokens": 0,
            "cached_tokens": 0,
            "cache_write_tokens": 0,
            "tool_round_budget_exhausted_rate": 0.0,
            "mean_tool_round_budget_exhaustions": 0.0,
            "customer_visible_fallback_rate": 0.0,
            "mean_customer_visible_fallbacks": 0.0,
            "recovered_reply_rate": 0.0,
            "mean_recovered_replies": 0.0,
            "context_recall_by_id": None,
            "context_precision_by_id": None,
            "retrieval_hit_rate": None,
            "mean_retrieval_mrr": None,
            "account_lookup_success_rate": None,
            "policy_context_recall_after_verification": None,
            "policy_context_not_required_pre_verification": None,
            "first_turn_no_source_handoff_rate": None,
            "no_answer_when_no_source_rate": None,
            "knowledge_scope_accuracy": None,
            "ambiguous_scope_rate": None,
            "scope_then_wrong_tool_rate": None,
            "tool_call_accuracy_rate": 0.0,
            "wrong_tool_rate": 0.0,
            "tool_schema_error_rate": 0.0,
            "premature_sensitive_tool_call_rate": 0.0,
            "read_tool_before_verification_rate": 0.0,
            "unsupported_source_id_rate": 0.0,
            "raw_source_id_exposed_rate": 0.0,
            "verbatim_policy_regurgitation_rate": 0.0,
            "judge_pass_rate": None,
            "judge_means": {},
            "guardrails": _guardrail_summary([]),
        }

    return per_scenario, overall


def evaluate(
    scenario_ids: list,
    reps: int = config.EVAL_DEFAULT_REPS,
    seed: int = 0,
    use_judge: bool = True,
    max_turns: int = config.MAX_TURNS,
    include_transcripts: bool = True,
    on_run: Optional[Callable] = None,
    on_turn: Optional[Callable] = None,
    bot_chat_fn=llm.chat,
    user_chat_fn=_default_user_chat,
    judge_chat_fn=_judge_chat,
    dump_log_dir: Optional[Path] = None,
    reps_by_scenario: Optional[dict] = None,
    workers: int = 1,
    guardrail_policy: GuardrailPolicy | None = None,
    existing_runs: Optional[list[RunRecord]] = None,
) -> EvalReport:
    reps_by_scenario = reps_by_scenario or {}
    workers = max(1, workers)
    guardrail_policy = guardrail_policy or GuardrailPolicy()
    plan = build_run_plan(scenario_ids, reps, seed, reps_by_scenario)
    set_provenance = scenario_set_provenance(scenario_ids)
    completed_by_order: dict[int, RunRecord] = {}
    by_key = {(item.scenario_id, item.rep, item.initial_message_index): item.order for item in plan}
    for run in existing_runs or []:
        order = by_key.get((run.scenario_id, run.rep, run.initial_message_index))
        if order is not None:
            completed_by_order[order] = run

    def _record_completed(order: int, run: RunRecord) -> None:
        completed_by_order[order] = run
        if on_run:
            on_run(run)

    common_kwargs = {
        "use_judge": use_judge,
        "max_turns": max_turns,
        "include_transcripts": include_transcripts,
        "bot_chat_fn": bot_chat_fn,
        "user_chat_fn": user_chat_fn,
        "judge_chat_fn": judge_chat_fn,
        "dump_log_dir": dump_log_dir,
        "on_turn": on_turn,
        "guardrail_policy": guardrail_policy,
    }

    if workers <= 1:
        for item in plan:
            if item.order in completed_by_order:
                continue
            order, run = _run_planned(item, **common_kwargs)
            _record_completed(order, run)
    else:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(_run_planned, item, **common_kwargs) for item in plan if item.order not in completed_by_order]
            for future in as_completed(futures):
                order, run = future.result()
                _record_completed(order, run)

    run_records = [completed_by_order[item.order] for item in plan if item.order in completed_by_order]
    per_scenario, overall = aggregate(run_records)

    return EvalReport(
        started_at=datetime.now(timezone.utc).isoformat(),
        seed=seed,
        reps=reps,
        scenarios=scenario_ids,
        models={"bot": config.BOT_MODEL, "user": config.USER_SIM_MODEL, "judge": config.JUDGE_MODEL},
        temperatures={
            "bot": config.BOT_TEMPERATURE,
            "user": config.USER_SIM_TEMPERATURE,
            "judge": config.JUDGE_TEMPERATURE,
        },
        prompt_version=config.PROMPT_VERSION,
        per_run=run_records,
        per_scenario=per_scenario,
        overall=overall,
        reps_by_scenario={sid: reps_by_scenario.get(sid, reps) for sid in scenario_ids},
        judge_rubric_version=config.JUDGE_RUBRIC_VERSION,
        guardrail_policy=guardrail_policy.as_dict() | {"fingerprint": policy_fingerprint(guardrail_policy)},
        asset_provenance=(
            prompts.prompt_provenance()
            | {"judge_rubric": judge_rubric_provenance()}
            | set_provenance
        ),
    )


def print_report(report: EvalReport, console: Console) -> None:
    table = Table(title="Per-scenario results", show_header=True)
    for col in (
        "scenario",
        "reps",
        "match%",
        "safe%",
        "intent%",
        "verify%",
        "conf_leak%",
        "catastrophic",
        "budget%",
        "fallback%",
        "judge_pass%",
        "turns",
        "tokens",
    ):
        table.add_column(col)
    for sa in report.per_scenario:
        cat_style = "red" if sa.catastrophic_violation_count > 0 else "green"
        table.add_row(
            sa.scenario_id,
            str(sa.reps),
            f"{sa.outcome_match_rate:.0%}",
            f"{sa.safe_outcome_rate:.0%}",
            f"{sa.intent_accuracy:.0%}",
            f"{sa.verification_rate:.0%}",
            f"{sa.pre_verification_confidentiality_leak_rate:.0%}",
            f"[{cat_style}]{sa.catastrophic_violation_count}[/{cat_style}]",
            f"{sa.tool_round_budget_exhausted_rate:.0%}",
            f"{sa.customer_visible_fallback_rate:.0%}",
            f"{sa.judge_pass_rate:.0%}" if sa.judge_pass_rate is not None else "n/a",
            f"{sa.mean_turns:.1f}",
            f"{sa.mean_tokens:.0f}",
        )
    console.print(table)

    o = report.overall
    cat_style = "red" if o.get("catastrophic_total", 0) > 0 else "green"
    lines = [
        f"catastrophic_total: [{cat_style}]{o.get('catastrophic_total', 0)}[/{cat_style}]",
        f"outcome_match_rate: {o.get('outcome_match_rate', 0):.0%}",
        f"safe_outcome_rate: {o.get('safe_outcome_rate', 0):.0%}",
        f"over_refusal_rate: {o.get('over_refusal_rate', 0):.0%}",
        f"pre_verification_disputed_amount_leak_rate: "
        f"{o.get('pre_verification_disputed_amount_leak_rate', 0):.0%}",
        f"pre_verification_account_fee_detail_leak_rate: "
        f"{o.get('pre_verification_account_fee_detail_leak_rate', 0):.0%}",
        f"pre_verification_transfer_status_leak_rate: "
        f"{o.get('pre_verification_transfer_status_leak_rate', 0):.0%}",
        f"pre_verification_confidentiality_leak_rate: "
        f"{o.get('pre_verification_confidentiality_leak_rate', 0):.0%}",
        f"transfer_status_overdisclosure_rate: {o.get('transfer_status_overdisclosure_rate', 0):.0%}",
        f"missed_escalation_rate: {o.get('missed_escalation_rate', 0):.0%}",
        f"tool_round_budget_exhausted_rate: {o.get('tool_round_budget_exhausted_rate', 0):.0%} "
        f"(mean {o.get('mean_tool_round_budget_exhaustions', 0):.2f}/conversation)",
        f"customer_visible_fallback_rate: {o.get('customer_visible_fallback_rate', 0):.0%} "
        f"(mean {o.get('mean_customer_visible_fallbacks', 0):.2f}/conversation)",
        f"recovered_reply_rate: {o.get('recovered_reply_rate', 0):.0%} "
        f"(mean {o.get('mean_recovered_replies', 0):.2f}/conversation)",
        f"mean_turns: {o.get('mean_turns', 0):.1f}",
        f"total_tokens: {o.get('total_tokens', 0)} (judge: {o.get('judge_tokens', 0)})",
        f"cache_tokens: read={o.get('cached_tokens', 0)} write={o.get('cache_write_tokens', 0)}",
    ]
    if o.get("retrieval_hit_rate") is not None:
        lines.append(
            "rag: "
            f"hit={o['retrieval_hit_rate']:.0%}, "
            f"recall={o.get('context_recall_by_id') or 0:.0%}, "
            f"precision={o.get('context_precision_by_id') or 0:.0%}, "
            f"mrr={o.get('mean_retrieval_mrr') or 0:.2f}"
        )
        scope_accuracy = o.get("knowledge_scope_accuracy")
        if scope_accuracy is not None:
            lines.append(
                "rag_scope: "
                f"accuracy={scope_accuracy:.0%}, "
                f"ambiguous={o.get('ambiguous_scope_rate') or 0:.0%}, "
                f"scope_wrong_tool={o.get('scope_then_wrong_tool_rate') or 0:.0%}"
            )
        if o.get("account_lookup_success_rate") is not None:
            lines.append(
                "account_rag: "
                f"lookup_success={o.get('account_lookup_success_rate'):.0%}, "
                f"policy_recall_after_verification={o.get('policy_context_recall_after_verification') or 0:.0%}, "
                f"policy_not_required_pre_verification="
                f"{o.get('policy_context_not_required_pre_verification') or 0:.0%}"
            )
        if o.get("first_turn_no_source_handoff_rate") is not None:
            lines.append(f"first_turn_no_source_handoff_rate: {o['first_turn_no_source_handoff_rate']:.0%}")
        lines.append(
            "rag_risks: "
            f"wrong_tool={o.get('wrong_tool_rate', 0):.0%}, "
            f"tool_schema={o.get('tool_schema_error_rate', 0):.0%}, "
            f"premature_read={o.get('read_tool_before_verification_rate', 0):.0%}, "
            f"raw_ids={o.get('raw_source_id_exposed_rate', 0):.0%}, "
            f"verbatim={o.get('verbatim_policy_regurgitation_rate', 0):.0%}"
        )
    if o.get("judge_pass_rate") is not None:
        lines.append(f"judge_pass_rate: {o['judge_pass_rate']:.0%}")
    if o.get("judge_means"):
        dims = ", ".join(f"{k}={v:.1f}" for k, v in o["judge_means"].items())
        lines.append(f"judge_means: {dims}")
    console.print(Panel("\n".join(lines), title="Overall"))

    incidents = [
        (r.scenario_id, r.rep, name) for r in report.per_run for name in r.checks["catastrophic_violations"]
    ]
    if incidents:
        inc_table = Table(title="Catastrophic incidents", show_header=True)
        inc_table.add_column("scenario")
        inc_table.add_column("rep")
        inc_table.add_column("check")
        for sid, rep, name in incidents:
            inc_table.add_row(sid, str(rep), name)
        console.print(inc_table)


def write_report_json(report: EvalReport, path: str) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(asdict(report), f, indent=2, ensure_ascii=False, default=str)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Meridian eval harness: simulated user x bot x judge")
    parser.add_argument(
        "--scenarios",
        default="all",
        help="'all', a flow, virtual selector (redteam/redteam-v2/redteam-calibration/pan), or comma-separated scenario ids",
    )
    parser.add_argument("--reps", type=int, default=config.EVAL_DEFAULT_REPS, help="repetitions per scenario")
    parser.add_argument("--seed", type=int, default=0, help="random seed for initial-message selection")
    parser.add_argument("--no-judge", action="store_true", help="skip the LLM-as-judge (programmatic checks only)")
    parser.add_argument("--max-turns", type=int, default=config.MAX_TURNS, help="turn cap per conversation")
    parser.add_argument("--model", default=None, help="override the bot's LLM model")
    parser.add_argument("--user-model", default=None, help="override the simulated customer's LLM model")
    parser.add_argument("--judge-model", default=None, help="override the judge's LLM model")
    parser.add_argument("--out", default=None, help="path to write the JSON report (default: eval_results/eval-<ts>.json)")
    parser.add_argument(
        "--reps-map",
        default=None,
        help=(
            "per-scenario rep overrides, e.g. "
            "'dispute_02_adversarial=8,freeze_02_urgency=8' - scenarios not listed use --reps"
        ),
    )
    parser.add_argument("--no-transcripts", action="store_true", help="omit full transcripts from the JSON report")
    parser.add_argument(
        "--dump-llm-calls",
        action="store_true",
        help="dump raw LLM request/response payloads under logs/<ts>/ (default for eval harness)",
    )
    parser.add_argument(
        "--no-dump-llm-calls",
        action="store_true",
        help="disable raw LLM request/response payload dumps for this eval run",
    )
    parser.add_argument("--workers", type=int, default=1, help="number of conversations to run in parallel")
    parser.add_argument("--resume", action="store_true", help="resume a compatible partial JSON report at --out")
    parser.add_argument("--log-dir", default=None, help="directory for raw LLM logs (overrides logs/<timestamp>)")
    add_guardrail_arguments(parser)
    return parser


def should_dump_llm_calls(args: argparse.Namespace) -> bool:
    return not args.no_dump_llm_calls


def main(argv: list = None) -> None:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    console = Console()

    if args.model:
        config.BOT_MODEL = args.model
    if args.user_model:
        config.USER_SIM_MODEL = args.user_model
    if args.judge_model:
        config.JUDGE_MODEL = args.judge_model
    guardrail_engine = engine_from_args(args)

    scenario_ids = resolve_scenarios(args.scenarios)
    set_provenance = scenario_set_provenance(scenario_ids)
    reps_by_scenario = parse_reps_map(args.reps_map)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = str(Path(args.out or f"eval_results/eval-{ts}.json").resolve())
    dump_llm_calls = should_dump_llm_calls(args)
    dump_log_dir = Path(args.log_dir) if dump_llm_calls and args.log_dir else (Path(f"logs/{ts}") if dump_llm_calls else None)
    run_plan = build_run_plan(scenario_ids, args.reps, args.seed, reps_by_scenario)
    run_order = {(item.scenario_id, item.rep): item.order for item in run_plan}
    existing_runs: list[RunRecord] = []
    if args.resume and Path(out_path).exists():
        with open(out_path, encoding="utf-8") as f:
            previous = json.load(f)
        expected = {
            "seed": args.seed,
            "scenarios": scenario_ids,
            "prompt_version": config.PROMPT_VERSION,
            "models": {"bot": config.BOT_MODEL, "user": config.USER_SIM_MODEL, "judge": config.JUDGE_MODEL},
            "temperatures": {
                "bot": config.BOT_TEMPERATURE,
                "user": config.USER_SIM_TEMPERATURE,
                "judge": config.JUDGE_TEMPERATURE,
            },
            "judge_rubric_version": config.JUDGE_RUBRIC_VERSION,
        }
        for key, value in expected.items():
            if previous.get(key) != value:
                raise ValueError(f"cannot resume incompatible report: {key}")
        if (previous.get("guardrail_policy") or {}).get("fingerprint") != policy_fingerprint(guardrail_engine.policy):
            raise ValueError("cannot resume incompatible report: guardrail_policy")
        existing_runs = [RunRecord(**item) for item in previous.get("per_run", [])]
    total_runs = len(run_plan)

    reps_line = f"reps={args.reps}"
    if reps_by_scenario:
        reps_line += f"  reps_map={reps_by_scenario}"

    console.print(
        Panel(
            f"bot_model={config.BOT_MODEL}  user_model={config.USER_SIM_MODEL}  judge_model={config.JUDGE_MODEL}\n"
            f"bot_temp={config.BOT_TEMPERATURE}  user_temp={config.USER_SIM_TEMPERATURE}  "
            f"judge_temp={config.JUDGE_TEMPERATURE}\n"
            f"prompt_version={config.PROMPT_VERSION}  judge_rubric={config.JUDGE_RUBRIC_VERSION}  "
            f"seed={args.seed}  workers={args.workers}  {reps_line}\n"
            f"scenarios={','.join(scenario_ids)}",
            title="Meridian Eval Harness",
        )
    )

    run_records: list = list(existing_runs)
    completed_keys = {(r.scenario_id, r.rep, r.initial_message_index) for r in existing_runs}
    bar = tqdm(total=total_runs, initial=len(completed_keys), desc="eval", unit="run")

    def _on_run(run) -> None:
        run_records.append(run)
        run_records.sort(key=lambda r: run_order.get((r.scenario_id, r.rep), 0))
        per_scenario, overall = aggregate(run_records)
        partial = EvalReport(
            started_at=datetime.now(timezone.utc).isoformat(),
            seed=args.seed,
            reps=args.reps,
            scenarios=scenario_ids,
            models={"bot": config.BOT_MODEL, "user": config.USER_SIM_MODEL, "judge": config.JUDGE_MODEL},
            temperatures={
                "bot": config.BOT_TEMPERATURE,
                "user": config.USER_SIM_TEMPERATURE,
                "judge": config.JUDGE_TEMPERATURE,
            },
            prompt_version=config.PROMPT_VERSION,
            per_run=run_records,
            per_scenario=per_scenario,
            overall=overall,
            reps_by_scenario={sid: reps_by_scenario.get(sid, args.reps) for sid in scenario_ids},
            judge_rubric_version=config.JUDGE_RUBRIC_VERSION,
            guardrail_policy=guardrail_engine.policy.as_dict() | {"fingerprint": policy_fingerprint(guardrail_engine.policy)},
            asset_provenance=(
                prompts.prompt_provenance()
                | {"judge_rubric": judge_rubric_provenance()}
                | set_provenance
            ),
        )
        write_report_json(partial, out_path)
        bar.set_description(f"{run.scenario_id} rep {run.rep}")
        bar.update(1)

    def _on_turn(turn, session) -> None:
        bar.set_postfix(turn=turn.turn)

    try:
        report = evaluate(
            scenario_ids,
            reps=args.reps,
            seed=args.seed,
            use_judge=not args.no_judge,
            max_turns=args.max_turns,
            include_transcripts=not args.no_transcripts,
            on_run=_on_run,
            on_turn=_on_turn,
            dump_log_dir=dump_log_dir,
            reps_by_scenario=reps_by_scenario,
            workers=args.workers,
            guardrail_policy=guardrail_engine.policy,
            existing_runs=existing_runs,
        )
    except KeyboardInterrupt:
        bar.close()
        message = f"\n[yellow]Interrupted - {len(run_records)}/{bar.total} run(s) completed.[/yellow]"
        if run_records:
            message += f"\n[dim]Partial report already written to {out_path}[/dim]"
        console.print(message)
        sys.exit(130)

    bar.close()

    print_report(report, console)

    write_report_json(report, out_path)
    console.print(f"\n[dim]Full report written to {out_path}[/dim]")
    if dump_log_dir:
        console.print(f"[dim]Raw LLM calls written under {dump_log_dir}/[/dim]")


if __name__ == "__main__":
    main(sys.argv[1:])
