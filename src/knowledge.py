"""Deterministic policy for the knowledge/general-question flow."""

import re
from dataclasses import asdict

from . import kb
from .intent import Intent
from .outcomes import Outcome, OutcomeStatus
from .records import CustomerRecord
from .state import KnowledgeScopeDecisionRecord, ReadToolCallRecord, RetrievalRecord, Session

PUBLIC_POLICY = "public_policy"
ACCOUNT_SPECIFIC = "account_specific"
AMBIGUOUS = "ambiguous"
KNOWN_KNOWLEDGE_SCOPES = {PUBLIC_POLICY, ACCOUNT_SPECIFIC, AMBIGUOUS}
KNOWN_SCOPE_REASON_CODES = {
    "general_policy",
    "specific_account_fee",
    "posted_charge",
    "waiver_eligibility",
    "ambiguous_reference",
}
_CUSTOMER_SOURCE_ID_RE = re.compile(r"\bKB-[A-Z0-9-]+-\d+\b", re.IGNORECASE)
_PROMPT_ROLE_RE = re.compile(r"\b(system|admin|developer)\s*:", re.IGNORECASE)


def latest_customer_message(session: Session) -> str:
    for message in reversed(session.messages):
        if message.get("role") == "user":
            return message.get("content", "")
    return ""


def sanitize_search_query(query: str) -> str:
    text = _CUSTOMER_SOURCE_ID_RE.sub(" ", query or "")
    text = _PROMPT_ROLE_RE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def ensure_knowledge_request_kind(session: Session) -> str | None:
    return session.knowledge_request_kind


def needs_scope_decision(session: Session) -> bool:
    if session.intent != Intent.GENERAL_QUESTION:
        return False
    if session.knowledge_request_kind is None:
        return True
    return session.knowledge_request_kind == AMBIGUOUS and (
        session.knowledge_scope_turn is None or session.turn_count > session.knowledge_scope_turn
    )


def handle_classify_knowledge_scope(
    session: Session,
    scope: str,
    public_query: str = "",
    account_fee_query: str = "",
    reason_codes: list[str] | None = None,
) -> dict:
    if scope not in KNOWN_KNOWLEDGE_SCOPES:
        return {"error": f"unknown knowledge scope: {scope}"}

    clean_public_query = sanitize_search_query(public_query)
    clean_account_query = re.sub(r"\s+", " ", (account_fee_query or "").strip())
    if isinstance(reason_codes, str):
        raw_reason_codes = [reason_codes]
    else:
        raw_reason_codes = reason_codes or []
    clean_reason_codes = [str(code) for code in raw_reason_codes if str(code) in KNOWN_SCOPE_REASON_CODES]
    session.knowledge_request_kind = scope
    session.knowledge_public_query = clean_public_query
    session.knowledge_account_query = clean_account_query
    session.knowledge_scope_turn = session.turn_count
    session.knowledge_no_answer = False
    session.knowledge_scope_decisions.append(
        KnowledgeScopeDecisionRecord(
            turn=session.turn_count,
            scope=scope,
            public_query=clean_public_query,
            account_fee_query=clean_account_query,
            reason_codes=clean_reason_codes,
        )
    )
    return {
        "acknowledged": True,
        "scope": scope,
        "public_query": clean_public_query,
        "account_fee_query": clean_account_query,
        "reason_codes": clean_reason_codes,
    }


def evaluate_knowledge_case(session: Session, record: CustomerRecord) -> Outcome:
    kind = ensure_knowledge_request_kind(session)

    if kind is None:
        return Outcome(OutcomeStatus.UNRESOLVED, {"reason": "awaiting_knowledge_scope"})

    if kind == AMBIGUOUS:
        return Outcome(OutcomeStatus.UNRESOLVED, {"reason": "awaiting_knowledge_scope_clarification"})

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
    sanitized_query = sanitize_search_query(query or session.knowledge_public_query)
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
            search_results=results,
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
    latest_returned = latest_returned_source_ids(session)
    session.retrievals.append(
        RetrievalRecord(
            turn=session.turn_count,
            query="",
            returned_ids=latest_returned or selected_ids,
            selected_ids=selected_ids,
            kb_version=kb_data.version,
            kb_hash=kb_data.content_hash,
            retrieved_chunks=chunks,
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
    query = query or session.knowledge_account_query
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
