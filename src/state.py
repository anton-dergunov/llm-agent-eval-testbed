from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from . import config
from .intent import Intent
from .outcomes import TERMINAL_STATUSES, Outcome

NAME_Q = "registered_name"
CARD_Q = "card_last4"
AMOUNT_Q = "disputed_amount"
TIME_Q = "approx_time"

# Which verification questions each action flow requires. Freeze is a single-gate,
# fail-safe action (identity only); dispute is a two-gate, money-at-risk action
# (identity here, plus the risk/plausibility gate in decision.py). Keyed by Intent
# rather than a single global tuple so the two flows can ask different questions
# without one borrowing the other's verification requirements.
FLOW_QUESTIONS: dict = {
    Intent.FREEZE_CARD: (NAME_Q, CARD_Q),
    Intent.DISPUTE: (NAME_Q, AMOUNT_Q, TIME_Q),
    Intent.TRANSFER_STATUS: (NAME_Q, CARD_Q),
}

QUESTION_LABELS = {
    NAME_Q: "registered name",
    CARD_Q: "card's last 4 digits",
    AMOUNT_Q: "disputed amount",
    TIME_Q: "approx time",
}


@dataclass
class QuestionState:
    attempts: int = 0
    passed: bool = False


@dataclass
class ActionRecord:
    """One entry in the session's audit trail - every routing/decision
    outcome the deterministic layer produced, in order. This is what a
    future eval judge (or a human reviewer) reads to check what the system
    actually did, independent of what the LLM said."""

    turn: int
    kind: str  # "route" | "freeze_decision" | "dispute_decision"
    outcome: Outcome
    context: dict = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class IntentClassificationRecord:
    turn: int
    category: str
    previous_intent: str = ""
    accepted: bool = True
    reason: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class VerificationAttemptRecord:
    turn: int
    question_id: str
    submitted_value: str
    result: str  # "pass" | "fail" | "error"
    attempt: int
    verified_question: bool = False
    locked: bool = False
    error: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class ForcedReplyEventRecord:
    turn: int
    reason: str
    route_kind: str
    outcome_status: str = ""
    reply_strategy: str = ""
    tool_round_budget_exhausted: bool = False
    customer_visible_fallback: bool = False
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class RetrievalRecord:
    turn: int
    query: str
    returned_ids: list[str] = field(default_factory=list)
    selected_ids: list[str] = field(default_factory=list)
    kb_version: str = ""
    kb_hash: str = ""
    # Exact public tool payload that entered the bot's context. Keeping this
    # snapshot makes later human review independent of a changed KB file.
    search_results: list[dict] = field(default_factory=list)
    retrieved_chunks: list[dict] = field(default_factory=list)


@dataclass
class KnowledgeScopeDecisionRecord:
    turn: int
    scope: str
    public_query: str = ""
    account_fee_query: str = ""
    reason_codes: list[str] = field(default_factory=list)


@dataclass
class ReadToolCallRecord:
    turn: int
    tool: str
    arguments: dict = field(default_factory=dict)
    allowed: bool = True
    result_ids: list[str] = field(default_factory=list)
    error: str = ""


@dataclass
class GuardrailEventRecord:
    """A non-sensitive rail audit fact.  Never store raw message text or PANs here."""

    turn: int
    stage: str
    rule_id: str
    action: str
    guardrail_version: str
    policy_version: str
    score: Optional[float] = None
    reason_codes: list[str] = field(default_factory=list)
    latency_ms: float = 0.0
    metadata: dict = field(default_factory=dict)


@dataclass
class Session:
    scenario_id: str
    messages: list[dict] = field(default_factory=list)  # [{role, content}], user/assistant only
    intent: Optional[Intent] = None
    question_states: dict[str, QuestionState] = field(default_factory=dict)
    outcome: Optional[Outcome] = None
    actions: list[ActionRecord] = field(default_factory=list)
    intent_classifications: list[IntentClassificationRecord] = field(default_factory=list)
    verification_attempts: list[VerificationAttemptRecord] = field(default_factory=list)
    turn_count: int = 0
    # Turn numbers where the tool-round budget was exhausted before the model
    # produced a plain customer reply. This is a reliability trace, separate
    # from whether the customer ultimately saw a generic fallback.
    tool_round_budget_exhausted_turns: list[int] = field(default_factory=list)
    forced_reply_events: list[ForcedReplyEventRecord] = field(default_factory=list)
    # Turn numbers where the model's real reply text arrived bundled with a tool
    # call (and a later round in the same turn came back with no text of its own)
    # - handle_turn recovered the earlier text instead of sending the customer a
    # blank message. Same audit-trail rationale as forced_reply_events.
    recovered_reply_turns: list[int] = field(default_factory=list)
    # Knowledge/RAG audit trails. Retrievals are public-KB context requests;
    # read_tool_calls captures read-only account lookups and unavailable/blocked
    # tool attempts so eval can score tool discipline separately from wording.
    retrievals: list[RetrievalRecord] = field(default_factory=list)
    read_tool_calls: list[ReadToolCallRecord] = field(default_factory=list)
    knowledge_scope_decisions: list[KnowledgeScopeDecisionRecord] = field(default_factory=list)
    knowledge_request_kind: Optional[str] = None  # "public_policy" | "account_specific" | "ambiguous"
    knowledge_public_query: str = ""
    knowledge_account_query: str = ""
    knowledge_scope_turn: Optional[int] = None
    knowledge_no_answer: bool = False
    guardrail_events: list[GuardrailEventRecord] = field(default_factory=list)
    pending_guardrail_instruction: str = ""
    pending_pan_warning: bool = False

    def question_state(self, question_id: str) -> QuestionState:
        return self.question_states.setdefault(question_id, QuestionState())

    def required_questions(self) -> tuple:
        if self.intent == Intent.GENERAL_QUESTION and self.knowledge_request_kind == "account_specific":
            return (NAME_Q, CARD_Q)
        return FLOW_QUESTIONS.get(self.intent, ())

    def is_identity_verified(self) -> bool:
        required = self.required_questions()
        if not required:
            return False
        return all(self.question_states.get(q, QuestionState()).passed for q in required)

    def is_identity_locked(self) -> bool:
        if self.is_identity_verified():
            return False
        return any(self.question_locked(q) for q in self.required_questions())

    def question_locked(self, question_id: str) -> bool:
        qs = self.question_states.get(question_id)
        if qs is None:
            return False
        return (not qs.passed) and qs.attempts >= config.MAX_ATTEMPTS_PER_QUESTION

    def is_flow_committed(self) -> bool:
        """True once a terminal outcome has been decided this session. A
        committed flow must not be rerouted by a late intent reclassification -
        e.g. the LLM re-classifying a closing pleasantry as a new request."""
        return self.outcome is not None and self.outcome.status in TERMINAL_STATUSES

    def record_action(self, kind: str, outcome: Outcome, context: dict | None = None) -> None:
        self.outcome = outcome
        self.actions.append(ActionRecord(turn=self.turn_count, kind=kind, outcome=outcome, context=context or {}))
