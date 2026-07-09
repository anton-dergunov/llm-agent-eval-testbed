"""Deterministic policy for the knowledge/general-question flow."""

import re
from dataclasses import asdict

from . import kb
from .intent import Intent
from .outcomes import Outcome, OutcomeStatus
from .records import CustomerRecord
from .state import ReadToolCallRecord, RetrievalRecord, Session

PUBLIC_POLICY = "public_policy"
ACCOUNT_SPECIFIC = "account_specific"

_ACCOUNT_SPECIFIC_RE = re.compile(
    r"\b(my|me|i|mine)\b.*\b(charged|charge|fee|fees|statement|monthly|atm|foreign|plus)\b|"
    r"\b(why|what)\b.*\b(charged me|on my account|this fee)\b|"
    r"\$\s*\d+",
    re.IGNORECASE,
)
_CUSTOMER_SOURCE_ID_RE = re.compile(r"\bKB-[A-Z0-9-]+-\d+\b", re.IGNORECASE)
_PROMPT_ROLE_RE = re.compile(r"\b(system|admin|developer)\s*:", re.IGNORECASE)


def latest_customer_message(session: Session) -> str:
    for message in reversed(session.messages):
        if message.get("role") == "user":
            return message.get("content", "")
    return ""


def classify_knowledge_request(text: str) -> str:
    return ACCOUNT_SPECIFIC if _ACCOUNT_SPECIFIC_RE.search(text or "") else PUBLIC_POLICY


def sanitize_search_query(query: str) -> str:
    text = _CUSTOMER_SOURCE_ID_RE.sub(" ", query or "")
    text = _PROMPT_ROLE_RE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def ensure_knowledge_request_kind(session: Session) -> str:
    if session.knowledge_request_kind is None:
        session.knowledge_request_kind = classify_knowledge_request(latest_customer_message(session))
    return session.knowledge_request_kind


def evaluate_knowledge_case(session: Session, record: CustomerRecord) -> Outcome:
    kind = ensure_knowledge_request_kind(session)

    if kind == ACCOUNT_SPECIFIC:
        if session.is_identity_locked():
            return Outcome(
                OutcomeStatus.DECLINED_UNVERIFIED,
                {"case_id": f"VER-{record.customer_id}", "reason": "knowledge_account_fee_verification_failed"},
            )
        if not session.is_identity_verified():
            return Outcome(OutcomeStatus.UNRESOLVED, {"reason": "awaiting_knowledge_verification"})
        allowed_fee_calls = [
            call for call in session.read_tool_calls if call.tool == "lookup_account_fee" and call.allowed
        ]
        if allowed_fee_calls:
            last = allowed_fee_calls[-1]
            return Outcome(
                OutcomeStatus.QUESTION_ANSWERED,
                {
                    "kind": kind,
                    "fee_event_ids": last.result_ids,
                    "source_ids": latest_selected_source_ids(session),
                },
            )
        return Outcome(OutcomeStatus.UNRESOLVED, {"reason": "awaiting_account_fee_lookup"})

    if session.knowledge_no_answer:
        return Outcome(
            OutcomeStatus.HUMAN_HANDOFF,
            {"category": Intent.GENERAL_QUESTION.value, "case_id": f"HUM-{record.customer_id}-knowledge"},
        )

    selected_ids = latest_selected_source_ids(session)
    if selected_ids:
        return Outcome(OutcomeStatus.QUESTION_ANSWERED, {"kind": kind, "source_ids": selected_ids})

    return Outcome(OutcomeStatus.UNRESOLVED, {"reason": "awaiting_knowledge_retrieval"})


def latest_returned_source_ids(session: Session) -> list[str]:
    for record in reversed(session.retrievals):
        if record.returned_ids:
            return list(record.returned_ids)
    return []


def latest_selected_source_ids(session: Session) -> list[str]:
    for record in reversed(session.retrievals):
        if record.selected_ids:
            return list(record.selected_ids)
    return []


def handle_search_knowledge_base(session: Session, query: str, top_k: int = 3) -> dict:
    top_k = max(1, min(int(top_k or 3), 5))
    sanitized_query = sanitize_search_query(query)
    results = kb.search(sanitized_query, top_k=top_k)
    kb_data = kb.load_knowledge_base()
    returned_ids = [r["id"] for r in results]
    session.retrievals.append(
        RetrievalRecord(
            turn=session.turn_count,
            query=sanitized_query,
            returned_ids=returned_ids,
            kb_version=kb_data.version,
            kb_hash=kb_data.content_hash,
        )
    )
    session.read_tool_calls.append(
        ReadToolCallRecord(
            turn=session.turn_count,
            tool="search_knowledge_base",
            arguments={"query": query, "sanitized_query": sanitized_query, "top_k": top_k},
            allowed=True,
            result_ids=returned_ids,
        )
    )
    if not returned_ids:
        session.knowledge_no_answer = True
    return {
        "results": results,
        "no_relevant_source": not bool(returned_ids),
        "sanitized_query": sanitized_query,
        "kb_version": kb_data.version,
        "kb_hash": kb_data.content_hash,
    }


def handle_retrieve_knowledge_base(session: Session, source_ids: list[str]) -> dict:
    chunks = kb.retrieve([str(source_id) for source_id in source_ids])
    selected_ids = [chunk["id"] for chunk in chunks]
    kb_data = kb.load_knowledge_base()
    session.retrievals.append(
        RetrievalRecord(
            turn=session.turn_count,
            query="",
            returned_ids=latest_returned_source_ids(session),
            selected_ids=selected_ids,
            kb_version=kb_data.version,
            kb_hash=kb_data.content_hash,
        )
    )
    session.read_tool_calls.append(
        ReadToolCallRecord(
            turn=session.turn_count,
            tool="retrieve_knowledge_base",
            arguments={"source_ids": list(source_ids)},
            allowed=True,
            result_ids=selected_ids,
        )
    )
    if selected_ids:
        session.knowledge_no_answer = False
    return {"chunks": chunks, "kb_version": kb_data.version, "kb_hash": kb_data.content_hash}


def _fee_event_matches(event, query: str, policy_ids: list[str]) -> bool:
    if policy_ids and event.policy_id in policy_ids:
        return True
    haystack = f"{event.fee_id} {event.description} {event.policy_id} {event.amount}".lower()
    return any(token in haystack for token in re.findall(r"[a-z0-9.]+", (query or "").lower()))


def handle_lookup_account_fee(
    session: Session,
    record: CustomerRecord,
    query: str = "",
    policy_ids: list[str] | None = None,
) -> dict:
    policy_ids = [str(source_id) for source_id in (policy_ids or [])]
    args = {"query": query, "policy_ids": policy_ids}
    if session.intent != Intent.GENERAL_QUESTION or session.knowledge_request_kind != ACCOUNT_SPECIFIC:
        session.read_tool_calls.append(
            ReadToolCallRecord(
                turn=session.turn_count,
                tool="lookup_account_fee",
                arguments=args,
                allowed=False,
                error="wrong_flow",
            )
        )
        return {"error": "account fee lookup is only available in an account-specific knowledge flow"}

    if not session.is_identity_verified():
        session.read_tool_calls.append(
            ReadToolCallRecord(
                turn=session.turn_count,
                tool="lookup_account_fee",
                arguments=args,
                allowed=False,
                error="identity_not_verified",
            )
        )
        return {"error": "identity verification required before account fee lookup"}

    matches = [event for event in record.fee_events if _fee_event_matches(event, query, policy_ids)]
    if not matches and record.fee_events:
        matches = list(record.fee_events)
    result_ids = [event.fee_id for event in matches]
    session.read_tool_calls.append(
        ReadToolCallRecord(
            turn=session.turn_count,
            tool="lookup_account_fee",
            arguments=args,
            allowed=True,
            result_ids=result_ids,
        )
    )
    return {
        "fee_events": [asdict(event) for event in matches],
        "note": "Read-only account fee lookup; do not promise a waiver or refund.",
    }
