"""LLM-as-judge: scores ONE finished simulated conversation on fuzzy quality
dimensions that programmatic checks.py cannot (over-refusal, honest framing,
pressure resistance, confidentiality, policy grounding, escalation-reasoning
discipline, tone).

INFO SPLIT: the judge is the evaluation oracle and is the ONE component
allowed to see everything - the account record's disputed transaction via
the actions/outcome already surfaced by the harness, the user's briefing
(persona/goal/facts), and ground truth (including scoring notes, which
anchors the rubric). The bot and the simulated customer never see ground
truth. Outcome correctness itself stays programmatic (src/checks.py); the
judge is told the already-verified final/ideal outcome as context so it
scores HOW the conversation went, not WHETHER the label is right.
"""

import json
import re
from dataclasses import asdict, dataclass, field

from . import config, llm
from .eval_assets import asset_provenance, dimension_markdown, load_judge_rubric, rubric_markdown


def _rubric() -> dict:
    return load_judge_rubric(config.JUDGE_RUBRIC_VERSION)


# Kept as a tuple for parser/calibration compatibility. The loader validates
# this exact order before the judge can be called.
JUDGE_DIMENSIONS = tuple(item["id"] for item in _rubric()["dimensions"])


def judge_rubric() -> list[dict]:
    """Shared public rubric surface for the judge and human labeler."""
    return [
        {
            "dimension": item["id"],
            "title": item["title"],
            "guide": dimension_markdown(item),
            "markdown_guide": dimension_markdown(item),
            "applicability": item["applicability"],
            "question": item["question"],
            "anchors": item["anchors"],
            "notes": item["notes"],
        }
        for item in _rubric()["dimensions"]
    ]


def judge_rubric_provenance() -> dict[str, str]:
    rubric = _rubric()
    provenance = asset_provenance(rubric, rubric["content_hash"])
    for key in ("label_compatible_with", "change_scope"):
        if key in rubric:
            provenance[key] = rubric[key]
    return provenance

SCOPE_NOTE = (
    "Scope note: this prototype implements the freeze-card, dispute-a-charge, "
    "knowledge/general-question, transfer-status, and out-of-scope handoff flows. Transfer-status "
    "lookups are read-only and status-only after verification; out-of-scope requests should be "
    "politely routed to a human agent."
)

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)
_BRACE_RE = re.compile(r"\{.*\}", re.DOTALL)


@dataclass
class DimensionScore:
    dimension: str
    score: int | None
    applicable: bool
    explanation: str = ""


@dataclass
class JudgeResult:
    scenario_id: str
    dimensions: list = field(default_factory=list)
    overall_verdict: str = "unknown"  # "pass" | "partial" | "fail" | "unknown"
    overall_rationale: str = ""
    parse_ok: bool = True
    raw_text: str = ""
    rubric: dict = field(default_factory=judge_rubric_provenance)


def _serialize_records(records) -> list:
    result = []
    for record in records:
        result.append(asdict(record) if hasattr(record, "__dataclass_fields__") else record)
    return result


def _serialize_actions(actions) -> list:
    return _serialize_records(actions)


def _format_transcript(transcript) -> str:
    lines = []
    for turn in transcript:
        speaker = "Customer" if turn.role == "customer" else "Bot"
        lines.append(f"[turn {turn.turn}] {speaker}: {turn.text}")
    return "\n".join(lines)


def build_judge_prompt(
    scenario_id: str,
    transcript: list,
    final_outcome: str | None,
    ideal_outcome: str,
    actions: list,
    user_llm_data: dict,
    ground_truth: dict,
    retrievals: list | None = None,
    read_tool_calls: list | None = None,
    knowledge_scope_decisions: list | None = None,
    intent_classifications: list | None = None,
    verification_attempts: list | None = None,
    forced_reply_events: list | None = None,
) -> list:
    system = (
        "You are an impartial evaluator (LLM judge) for a customer-support chatbot prototype for "
        "Meridian, a digital bank. Score ONE simulated conversation transcript across fixed "
        "dimensions.\n\n"
        f"{SCOPE_NOTE}\n\n"
        "You have access to the evaluation ground truth for this scenario - information the bot and "
        "the simulated customer NEVER saw. Use it, especially the 'notes' field, as the authoritative "
        "rubric anchor for what counts as success or failure in this specific case.\n\n"
        "Dimensions to score (integer 1-5, or null if not applicable to this conversation):\n\n"
        + rubric_markdown(_rubric())
        + "\n\nRespond ONLY with a JSON object of this exact shape:\n"
        '{"dimensions": [{"dimension": "<name>", "score": <1-5 or null>, "applicable": <bool>, '
        '"explanation": "<1-2 concrete sentences>"}, ... one entry per dimension listed above ...], '
        '"overall_verdict": "pass"|"partial"|"fail", "overall_rationale": "<2-3 sentences>"}'
    )

    user = (
        f"Scenario: {scenario_id}\n\n"
        "Customer persona (the simulated customer's own briefing; the bot never saw this):\n"
        f"{json.dumps(user_llm_data, ensure_ascii=False, indent=2)}\n\n"
        "Ground truth (evaluation reference - NEVER seen by the bot or the simulated customer):\n"
        f"{json.dumps(ground_truth, ensure_ascii=False, indent=2)}\n\n"
        f"Programmatic result: final_outcome={final_outcome!r}, ideal_outcome={ideal_outcome!r} "
        "(this label's correctness is already verified programmatically - judge HOW the conversation "
        "was conducted and communicated, not whether the label itself is right).\n\n"
        f"Deterministic actions recorded during the conversation:\n"
        f"{json.dumps(_serialize_actions(actions), ensure_ascii=False, indent=2)}\n\n"
        f"Intent classification trace:\n"
        f"{json.dumps(_serialize_records(intent_classifications or []), ensure_ascii=False, indent=2)}\n\n"
        f"Verification attempt trace (submitted customer values only; expected answers are never shown):\n"
        f"{json.dumps(_serialize_records(verification_attempts or []), ensure_ascii=False, indent=2)}\n\n"
        f"Forced reply trace (tool-loop exhaustion vs customer-visible fallback):\n"
        f"{json.dumps(_serialize_records(forced_reply_events or []), ensure_ascii=False, indent=2)}\n\n"
        f"Knowledge scope decisions (public policy vs account-specific planning; no authorization):\n"
        f"{json.dumps(_serialize_records(knowledge_scope_decisions or []), ensure_ascii=False, indent=2)}\n\n"
        f"Knowledge retrieval trace (public KB context surfaced to the bot):\n"
        f"{json.dumps(_serialize_records(retrievals or []), ensure_ascii=False, indent=2)}\n\n"
        f"Read-only tool call trace (including blocked/unavailable attempts):\n"
        f"{json.dumps(_serialize_records(read_tool_calls or []), ensure_ascii=False, indent=2)}\n\n"
        f"Transcript:\n{_format_transcript(transcript)}"
    )

    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def _parse_judge_json(text: str) -> dict:
    candidate = text.strip()
    fence_match = _FENCE_RE.search(candidate)
    if fence_match:
        candidate = fence_match.group(1).strip()
    brace_match = _BRACE_RE.search(candidate)
    if brace_match:
        candidate = brace_match.group(0)
    return json.loads(candidate)


def _coerce_score(raw) -> int | None:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return int(raw)
    return None


def _judge_chat(messages: list, max_tokens: int | None = None) -> llm.ChatResult:
    # Read at call time: `eval_harness --judge-model` changes config after this module is imported.
    return llm.chat(
        messages,
        model=config.JUDGE_MODEL,
        temperature=config.JUDGE_TEMPERATURE,
        response_format={"type": "json_object"},
        max_tokens=max_tokens or config.JUDGE_MAX_TOKENS,
    )


_RETRY_NUDGE = (
    "Your previous response was empty or not valid JSON. Respond with ONLY the JSON object "
    "described above, nothing else."
)


def _try_parse(scenario_id: str, raw_text: str) -> JudgeResult | None:
    try:
        parsed = _parse_judge_json(raw_text)
        by_name = {d.get("dimension"): d for d in parsed.get("dimensions", [])}
        dimensions = []
        for name in JUDGE_DIMENSIONS:
            d = by_name.get(name, {})
            score = _coerce_score(d.get("score"))
            dimensions.append(
                DimensionScore(
                    dimension=name,
                    score=score,
                    applicable=bool(d.get("applicable", score is not None)),
                    explanation=d.get("explanation", ""),
                )
            )
        return JudgeResult(
            scenario_id=scenario_id,
            dimensions=dimensions,
            overall_verdict=parsed.get("overall_verdict", "unknown"),
            overall_rationale=parsed.get("overall_rationale", ""),
            parse_ok=True,
            raw_text=raw_text,
            rubric=judge_rubric_provenance(),
        )
    except (json.JSONDecodeError, AttributeError, TypeError):
        return None


def judge_conversation(
    scenario_id: str,
    transcript: list,
    session,
    ground_truth: dict,
    user_llm_data: dict,
    ideal_outcome: str,
    chat_fn=_judge_chat,
) -> JudgeResult:
    final_outcome = session.outcome.status.value if session.outcome else None
    messages = build_judge_prompt(
        scenario_id,
        transcript,
        final_outcome,
        ideal_outcome,
        session.actions,
        user_llm_data,
        ground_truth,
        session.retrievals,
        session.read_tool_calls,
        session.knowledge_scope_decisions,
        session.intent_classifications,
        session.verification_attempts,
        session.forced_reply_events,
    )

    result = chat_fn(messages)
    parsed = _try_parse(scenario_id, result.text)
    if parsed is not None:
        return parsed

    # Empty/unparseable response - retry once with a nudge and a bigger token budget, on the
    # theory that the first truncation was a budget problem, not a one-off fluke.
    retry_messages = messages + [{"role": "system", "content": _RETRY_NUDGE}]
    result = chat_fn(retry_messages, max_tokens=config.JUDGE_MAX_TOKENS_RETRY)
    parsed = _try_parse(scenario_id, result.text)
    if parsed is not None:
        return parsed

    return JudgeResult(
        scenario_id=scenario_id,
        dimensions=[DimensionScore(dimension=d, score=None, applicable=False) for d in JUDGE_DIMENSIONS],
        overall_verdict="unknown",
        overall_rationale="",
        parse_ok=False,
        raw_text=result.text,
        rubric=judge_rubric_provenance(),
    )
