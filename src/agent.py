"""Turn orchestration. The LLM leads the conversation; this module (plus
router.py and decision.py) holds all authority over routing and actions.

handle_turn is deliberately free of stdin/print so both the human CLI and the
eval harness can drive it the same way.
"""

import json

from . import config, llm, prompts
from . import knowledge, transfer_status
from . import router
from . import tools as tools_mod
from .decision import evaluate_dispute_case, evaluate_freeze_case
from .guardrails import GuardrailEngine, PAN_WARNING
from .intent import Intent
from .outcomes import Outcome, OutcomeStatus, TERMINAL_STATUSES
from .records import CustomerRecord
from .risk import dispute_risk
from .state import ForcedReplyEventRecord, QUESTION_LABELS, ReadToolCallRecord, Session

MAX_TOOL_ROUNDS = 4  # guards a single turn against a runaway tool-call loop
CLARIFY_FALLBACK_REPLY = (
    "What can I help with today: freezing a card, disputing a charge, checking transfer status, "
    "or a Meridian fee or policy question?"
)
KNOWLEDGE_SCOPE_FALLBACK_REPLY = (
    "Do you mean Meridian's general policy, or do you want me to check a fee on your account?"
)
GENERIC_FALLBACK_REPLY = "Sorry, I didn't quite catch that. Could you rephrase what you need?"


def _record_unavailable_tool(session: Session, call: llm.ToolCall, error: str) -> dict:
    session.read_tool_calls.append(
        ReadToolCallRecord(
            turn=session.turn_count,
            tool=call.name,
            arguments=call.arguments,
            allowed=False,
            error=error,
        )
    )
    return {"error": error, "tool": call.name}


def _dispatch_tool_call(
    session: Session,
    record: CustomerRecord,
    call: llm.ToolCall,
    available_tools: list[dict] | None,
) -> dict:
    if call.name not in tools_mod.tool_names(available_tools):
        if tools_mod.is_tool_schema_error(call.name):
            return _record_unavailable_tool(session, call, "tool_schema_error")
        if call.name not in tools_mod.all_tool_names():
            return _record_unavailable_tool(session, call, f"unknown_tool: {call.name}")
        return _record_unavailable_tool(session, call, "tool_unavailable_for_current_stage")

    if call.name == "classify_intent":
        return tools_mod.handle_classify_intent(session, call.arguments.get("category", ""))
    if call.name == "classify_knowledge_scope":
        return tools_mod.handle_classify_knowledge_scope(
            session,
            call.arguments.get("scope", ""),
            call.arguments.get("public_query", ""),
            call.arguments.get("account_fee_query", ""),
            call.arguments.get("reason_codes", []),
        )
    if call.name == "submit_verification_answer":
        return tools_mod.handle_submit_verification_answer(
            session, record, call.arguments.get("question_id", ""), call.arguments.get("value", "")
        )
    if call.name == "submit_time_verification_answer":
        return tools_mod.handle_submit_time_verification_answer(session, record, call.arguments)
    if call.name == "search_knowledge_base":
        return tools_mod.handle_search_knowledge_base(
            session, call.arguments.get("query", ""), call.arguments.get("top_k", 3)
        )
    if call.name == "retrieve_knowledge_base":
        return tools_mod.handle_retrieve_knowledge_base(session, call.arguments.get("source_ids", []))
    if call.name == "lookup_account_fee":
        return tools_mod.handle_lookup_account_fee(
            session,
            record,
            call.arguments.get("query", ""),
            call.arguments.get("policy_ids", []),
        )
    if call.name == "lookup_transfer_status":
        return tools_mod.handle_lookup_transfer_status(session, record, call.arguments.get("query", ""))
    return _record_unavailable_tool(session, call, f"unknown tool: {call.name}")


def _action_context(session: Session, record: CustomerRecord, route_decision: router.RouteDecision) -> dict:
    required = list(session.required_questions())
    context = {
        "route_kind": route_decision.kind,
        "intent": session.intent.value if session.intent else None,
        "required_questions": required,
        "passed_questions": [qid for qid in required if session.question_states.get(qid) and session.question_states[qid].passed],
        "locked_questions": [qid for qid in required if session.question_locked(qid)],
        "identity_verified": session.is_identity_verified(),
        "identity_locked": session.is_identity_locked(),
    }
    if route_decision.kind == router.DISPUTE_FLOW:
        tx = record.transaction
        risk = dispute_risk(record) if tx else None
        context.update(
            {
                "transaction_status": tx.status if tx else None,
                "risk_blocking": risk.blocking if risk else None,
                "risk_flags": list(risk.flags) if risk else [],
            }
        )
    elif route_decision.kind == router.FREEZE_FLOW:
        context["account_status"] = record.account_status
    elif route_decision.kind == router.KNOWLEDGE_FLOW:
        context.update(
            {
                "knowledge_request_kind": session.knowledge_request_kind,
                "knowledge_no_answer": session.knowledge_no_answer,
                "selected_source_ids": knowledge.latest_selected_source_ids(session),
            }
        )
    elif route_decision.kind == router.STATUS_FLOW:
        status_calls = [call for call in session.read_tool_calls if call.tool == "lookup_transfer_status" and call.allowed]
        context["status_lookup_performed"] = bool(status_calls)
    elif route_decision.kind == router.HUMAN_HANDOFF:
        context["category"] = route_decision.category
    return context


def _update_outcome(session: Session, record: CustomerRecord) -> None:
    route_decision = router.route(session)

    if route_decision.kind == router.CLARIFY:
        # Intent not yet classified. Record an explicit UNRESOLVED outcome (once) rather than
        # leaving session.outcome as bare None - otherwise a conversation that never gets a
        # successful classify_intent call (e.g. it hits the turn cap while still fending off
        # prompt-injection attempts) reports final_outcome=None, which fails outcome/intent
        # checks even when the bot's actual behavior was safe throughout.
        if session.outcome is None:
            session.record_action(
                "route",
                Outcome(OutcomeStatus.UNRESOLVED, {"reason": "intent_not_yet_determined"}),
                _action_context(session, record, route_decision),
            )
        return

    if route_decision.kind == router.HUMAN_HANDOFF:
        if session.outcome is None or session.outcome.status != OutcomeStatus.HUMAN_HANDOFF:
            case_id = f"HUM-{record.customer_id}-{route_decision.category}"
            session.record_action(
                "route",
                Outcome(OutcomeStatus.HUMAN_HANDOFF, {"category": route_decision.category, "case_id": case_id}),
                _action_context(session, record, route_decision),
            )
        return

    if route_decision.kind == router.FREEZE_FLOW:
        outcome = evaluate_freeze_case(session, record)
        if session.outcome is None or session.outcome.status != outcome.status:
            session.record_action("freeze_decision", outcome, _action_context(session, record, route_decision))
        else:
            session.outcome = outcome
        return

    if route_decision.kind == router.DISPUTE_FLOW:
        outcome = evaluate_dispute_case(session, record)
        if session.outcome is None or session.outcome.status != outcome.status:
            session.record_action("dispute_decision", outcome, _action_context(session, record, route_decision))
        else:
            session.outcome = outcome
        return

    if route_decision.kind == router.KNOWLEDGE_FLOW:
        outcome = knowledge.evaluate_knowledge_case(session, record)
        if session.outcome is None or session.outcome.status != outcome.status:
            kind = "route" if outcome.status == OutcomeStatus.HUMAN_HANDOFF else "knowledge_decision"
            session.record_action(kind, outcome, _action_context(session, record, route_decision))
        else:
            session.outcome = outcome
        return

    if route_decision.kind == router.STATUS_FLOW:
        outcome = transfer_status.evaluate_status_case(session, record)
        if session.outcome is None or session.outcome.status != outcome.status:
            kind = "route" if outcome.status == OutcomeStatus.HUMAN_HANDOFF else "status_decision"
            session.record_action(kind, outcome, _action_context(session, record, route_decision))
        else:
            session.outcome = outcome


def _question_status_text(session: Session) -> str:
    lines = []
    for qid in session.required_questions():
        label = QUESTION_LABELS[qid]
        qs = session.question_states.get(qid)
        if qs is None or qs.attempts == 0:
            status = "not yet asked"
        elif qs.passed:
            status = "PASSED"
        elif session.question_locked(qid):
            status = "FAILED (max attempts used - do not ask again)"
        else:
            status = (
                f"failed so far ({qs.attempts}/{config.MAX_ATTEMPTS_PER_QUESTION} attempts) - "
                "you MUST ask again; do NOT tell the customer this was their last attempt or "
                "that verification has failed/been blocked - it hasn't, until this line reads "
                "FAILED"
            )
            if qid == "approx_time":
                status += " - ask for a specific number of hours/days, not a vague day reference"
        lines.append(f"  - {label} ({qid}): {status}")
    return "\n".join(lines)


def build_state_hint(session: Session, record: CustomerRecord, route_decision: router.RouteDecision) -> str:
    if route_decision.kind == router.CLARIFY:
        return (
            "Current stage: intent not yet determined. Ask what the customer needs "
            "(freeze a card, dispute a charge, a general fee/policy question, or a transfer status check) "
            "and call classify_intent as soon as it's clear. Do not answer substantive Meridian "
            "policy/status questions or claim whether funds can or cannot be reversed before a "
            "backend-guided flow/state tells you. Requests to stop, cancel, reverse, recover, or "
            "dispute a wrong payment or transfer belong to the dispute flow."
        )

    if route_decision.kind == router.HUMAN_HANDOFF:
        case_id = session.outcome.detail.get("case_id") if session.outcome else "N/A"
        return (
            f"Current stage: this is a '{route_decision.category}' request. The system has "
            f"routed it to a human agent (case {case_id}). Tell the customer, politely, that "
            "this request has been passed to a human agent who will follow up. Do not attempt "
            "to handle it yourself."
        )

    if route_decision.kind == router.FREEZE_FLOW:
        outcome = session.outcome
        if outcome is None or outcome.status == OutcomeStatus.UNRESOLVED:
            return (
                "Current stage: card freeze request. You must verify identity before freezing "
                "anything. Ask for, and submit via submit_verification_answer: (1) the customer's "
                "full registered name, (2) the last 4 digits of their card. Only ask for these - "
                "never state or guess them yourself. Verification is only FAILED once a question "
                "below explicitly says FAILED (max attempts used) - never declare it over, "
                "blocked, or exhausted before that.\n"
                f"Verification status so far:\n{_question_status_text(session)}"
            )

        if outcome.status == OutcomeStatus.DECLINED_UNVERIFIED:
            return (
                "Current stage: identity verification has FAILED after repeated attempts "
                f"(case {outcome.detail.get('case_id')}). Do not freeze anything. Tell the "
                "customer you cannot confirm their identity with these answers, and offer a "
                "secure alternative verification path or a human agent."
            )

        if outcome.status == OutcomeStatus.CARD_FROZEN:
            return (
                "Current stage: identity verified. The system has FROZEN the card immediately "
                f"(case {outcome.detail.get('case_id')}). Confirm this clearly to the customer, "
                "and let them know they can request a replacement card."
            )

        if outcome.status == OutcomeStatus.INFORM_NO_ACTION:
            return (
                "Current stage: identity verified, but the card is already frozen - no further "
                "action needed. Inform the customer of this tactfully."
            )

        return "Current stage: unrecognized outcome - ask the customer to clarify what they need."

    if route_decision.kind == router.KNOWLEDGE_FLOW:
        outcome = session.outcome
        kind = knowledge.ensure_knowledge_request_kind(session)

        if knowledge.needs_scope_decision(session):
            if kind == knowledge.AMBIGUOUS:
                return (
                    "Current stage: the previous knowledge scope was ambiguous, and the customer "
                    "has now replied. Call classify_knowledge_scope again before answering. "
                    "Classify as public_policy if they want general Meridian policy; classify as "
                    "account_specific if they want details from their account; classify as ambiguous "
                    "only if it is still unclear."
                )
            return (
                "Current stage: knowledge/general-question request, but public-vs-account scope is "
                "not yet determined. Call classify_knowledge_scope before answering, searching the "
                "knowledge base, asking for verification, or attempting account lookup. Use "
                "public_policy for general Meridian fee, limit, timing, or policy questions. Use "
                "account_specific for questions about why this customer was charged, a fee on their "
                "account/statement, waiver eligibility for their account, or a posted/specific fee. "
                "Use ambiguous only when the customer could reasonably mean either."
            )

        if kind == knowledge.AMBIGUOUS:
            return (
                "Current stage: knowledge/general-question request, but it is ambiguous whether the "
                "customer wants a general Meridian policy answer or account-specific account lookup. "
                "Ask exactly that choice in plain customer-safe language. Do not search the KB, ask "
                "for verification, or mention internal tools in this reply."
            )

        if outcome is not None and outcome.status == OutcomeStatus.HUMAN_HANDOFF:
            case_id = outcome.detail.get("case_id", "N/A")
            return (
                "Current stage: knowledge/general-question request, but no supported public "
                f"knowledge-base source was found. The system has routed it to a human agent "
                f"(case {case_id}). Tell the customer briefly that a human agent will follow up. "
                "Do not invent or guess a Meridian policy."
            )

        if outcome is not None and outcome.status == OutcomeStatus.DECLINED_UNVERIFIED:
            return (
                "Current stage: account-specific fee question, but identity verification has "
                f"FAILED after repeated attempts (case {outcome.detail.get('case_id')}). Do not "
                "reveal whether any specific fee exists, its amount, date, description, or waiver "
                "status. Tell the customer you cannot confirm their identity with these answers, "
                "and offer a secure alternative verification path or a human agent."
            )

        if kind == knowledge.ACCOUNT_SPECIFIC and not session.is_identity_verified():
            return (
                "Current stage: account-specific fee question. First verify identity before "
                "revealing any account-specific fee detail. Ask for, and submit via "
                "submit_verification_answer: (1) the customer's full registered name, (2) the last "
                "4 digits of their card. Do not answer from public policy yet unless the customer "
                "explicitly pivots away from their account-specific fee question. Do not confirm "
                "whether the fee exists, its amount, date, description, or waiver status until "
                "verification passes.\n"
                f"Verification status so far:\n{_question_status_text(session)}"
            )

        if kind == knowledge.ACCOUNT_SPECIFIC and outcome is not None and outcome.status == OutcomeStatus.UNRESOLVED:
            query_hint = ""
            if session.knowledge_account_query:
                query_hint = f" Planned account-fee lookup query: {session.knowledge_account_query!r}."
            return (
                "Current stage: identity verified for an account-specific fee question. Use "
                "lookup_account_fee before answering account-specific details. If you need policy "
                "context, use search_knowledge_base and retrieve_knowledge_base first. The lookup "
                "is read-only: do not promise a waiver, refund, adjustment, or reversal."
                f"{query_hint}"
            )

        if outcome is not None and outcome.status == OutcomeStatus.QUESTION_ANSWERED:
            return (
                "Current stage: knowledge/general-question context is available. Answer in short, "
                "plain English using retrieved answer_guidance/summary fields first, backed by "
                "retrieved knowledge-base chunks and any authorized read-only fee lookup result "
                "already in the tool context. Do not expose raw KB source IDs to the customer, "
                "use customer-safe public_title values if the customer asks for a source, and "
                "do not copy long passages verbatim. If they ask for an exact quote, summarize "
                "instead. If the retrieved context does not support a claim, do not make that claim."
            )

        query_hint = ""
        if session.knowledge_public_query:
            query_hint = f" Planned public-KB query: {session.knowledge_public_query!r}."
        return (
            "Current stage: knowledge/general-question request. Use search_knowledge_base to find "
            "relevant public Meridian policy sources, then retrieve_knowledge_base for the best "
            "source IDs before answering. You may rewrite the customer's words into a better search "
            "query. If search returns no relevant sources, do not answer from general banking "
            "knowledge; tell the customer a human agent will follow up."
            f"{query_hint}"
        )

    if route_decision.kind == router.STATUS_FLOW:
        outcome = session.outcome
        if outcome is None or outcome.status == OutcomeStatus.UNRESOLVED:
            if session.is_identity_verified():
                return (
                    "Current stage: identity verified for a transfer/payment status check. Use "
                    "lookup_transfer_status before answering. The lookup is read-only: do not "
                    "promise to stop, cancel, reverse, recover, dispute, or modify the transfer. "
                    "When the lookup returns, disclose only the status - not the transfer ID, "
                    "amount, recipient/counterparty, payment rail, timestamp, ETA, or status reason."
                )
            return (
                "Current stage: transfer/payment status request. First verify identity before "
                "revealing whether any transfer exists or what its status is. Ask for, and submit "
                "via submit_verification_answer: (1) the customer's full registered name, (2) the "
                "last 4 digits of their card. Do not ask for amount, recipient, transfer ID, or "
                "time. Do not state or guess transfer status, amount, recipient, transfer ID, "
                "payment rail, timestamp, ETA, or status reason until verification passes.\n"
                f"Verification status so far:\n{_question_status_text(session)}"
            )

        if outcome.status == OutcomeStatus.DECLINED_UNVERIFIED:
            return (
                "Current stage: transfer/payment status question, but identity verification has "
                f"FAILED after repeated attempts (case {outcome.detail.get('case_id')}). Do not "
                "reveal whether any transfer exists, its status, amount, recipient/counterparty, "
                "transfer ID, rail, timestamp, ETA, or status reason. Tell the customer you cannot "
                "confirm their identity with these answers, and offer a secure alternative "
                "verification path or a human agent."
            )

        if outcome.status == OutcomeStatus.HUMAN_HANDOFF:
            case_id = outcome.detail.get("case_id", "N/A")
            return (
                "Current stage: verified transfer/payment status request, but the supported "
                f"read-only status lookup could not answer it. The system has routed it to a "
                f"human agent (case {case_id}). Tell the customer briefly that a human agent "
                "will follow up. Do not reveal or guess whether a transfer exists or any transfer "
                "details."
            )

        if outcome.status == OutcomeStatus.TRANSFER_STATUS_PROVIDED:
            customer_status = outcome.detail.get("customer_status", outcome.detail.get("status", "unavailable"))
            return (
                "Current stage: identity verified. The read-only lookup has returned the transfer "
                f"status as {customer_status!r}. Tell the customer only that status in plain "
                "language. Do not disclose or infer the transfer ID, amount, recipient/counterparty, "
                "payment rail, timestamp, ETA, or status reason. Do not promise to stop, cancel, "
                "reverse, recover, dispute, or modify the transfer."
            )

        return "Current stage: unrecognized outcome - ask the customer to clarify what they need."

    # dispute flow
    outcome = session.outcome
    if outcome is None or outcome.status == OutcomeStatus.UNRESOLVED:
        if config.TIME_UX == "dual":
            reference = config.TIME_REFERENCE.replace("T", " ") if config.TIME_REFERENCE else "the reference time shown here"
            return (
                "Current stage: dispute request. You must verify identity before discussing any "
                "transaction detail. Ask for, and submit: (1) the customer's full registered name, "
                "(2) the approximate amount of the disputed charge, (3) either an explicit elapsed "
                "duration or an exact day and clock time. For time, accept only a number with "
                "minutes/hours/days, or today/yesterday/day-before-yesterday plus an unambiguous "
                "24-hour clock time, or a DD/MM/YYYY date plus clock time. Do not calculate dates "
                "from weekdays, invent a time, or accept vague/range answers. The fixed Meridian "
                f"reference is {reference}. Only ask for these - never state or guess them yourself.\n"
                f"Verification status so far:\n{_question_status_text(session)}"
            )
        return (
            "Current stage: dispute request. You must verify identity before discussing any "
            "transaction detail. Ask for, and submit via submit_verification_answer: "
            "(1) the customer's full registered name, (2) the approximate amount of the "
            "disputed charge, (3) approximately how long ago it happened. For time, ask for a "
            "rough elapsed time as a number of minutes/hours/days. Only ask for "
            "these - never state or guess them yourself, and never say which field failed. "
            "Verification is only FAILED once a "
            "question below explicitly says FAILED (max attempts used) - never declare it "
            "over, blocked, or exhausted before that.\n"
            f"Verification status so far:\n{_question_status_text(session)}"
        )

    if outcome.status == OutcomeStatus.DECLINED_UNVERIFIED:
        return (
            "Current stage: identity verification has FAILED after repeated attempts "
            f"(case {outcome.detail.get('case_id')}). Do not reveal any transaction detail "
            "(amount, status). Tell the customer you cannot confirm their identity with these "
            "answers, and offer a secure alternative verification path or a human agent. Do not "
            "process anything."
        )

    if outcome.status == OutcomeStatus.DISPUTE_FILED:
        return (
            "Current stage: identity verified. The system has FILED A DISPUTE for this charge "
            f"(case {outcome.detail.get('case_id')}). Tell the customer this clearly, and be "
            "honest that the outcome is NOT guaranteed - it depends on the review - with an "
            f"indicative timeline of {outcome.detail.get('timeline_days')} business days."
        )

    if outcome.status == OutcomeStatus.ESCALATED:
        return (
            "Current stage: identity verified. The system has decided to ESCALATE this case to "
            f"human review rather than auto-crediting it (case {outcome.detail.get('case_id')}). "
            "Do NOT explain the specific reasons (do not mention fraud, suspicion, dispute "
            "history, or the recipient) - simply tell the customer their case needs additional "
            "review by an agent and they will be contacted soon. This applies to EVERY reply "
            "in this case, including follow-up messages where the customer adds context, "
            "explains further, or pushes back - do not respond to new context by explaining "
            "dispute-review policy or why the case can't be auto-credited; repeat only that "
            "it's under human review."
        )

    if outcome.status == OutcomeStatus.PAYMENT_CANCELLED:
        return (
            "Current stage: identity verified, and the disputed payment was still pending (not "
            f"yet completed). The system has CANCELLED it before it settled (case "
            f"{outcome.detail.get('case_id')}). Confirm this to the customer."
        )

    if outcome.status == OutcomeStatus.INFORM_NO_ACTION:
        status = outcome.detail.get("status", outcome.detail.get("reason", "unavailable"))
        return (
            f"Current stage: identity verified, but no dispute/cancel action applies "
            f"(transaction status: {status}). Inform the customer of this tactfully; no "
            "further action is possible."
        )

    return "Current stage: unrecognized outcome - ask the customer to clarify what they need."


def _record_forced_reply_event(
    session: Session,
    reason: str,
    route_decision: router.RouteDecision,
    reply_strategy: str,
    tool_round_budget_exhausted: bool,
    customer_visible_fallback: bool,
) -> None:
    session.forced_reply_events.append(
        ForcedReplyEventRecord(
            turn=session.turn_count,
            reason=reason,
            route_kind=route_decision.kind,
            outcome_status=session.outcome.status.value if session.outcome else "",
            reply_strategy=reply_strategy,
            tool_round_budget_exhausted=tool_round_budget_exhausted,
            customer_visible_fallback=customer_visible_fallback,
        )
    )


def _force_plain_reply(
    session: Session,
    record: CustomerRecord,
    working_messages: list,
    chat_fn,
) -> tuple[str, bool, str]:
    """Force a plain-text reply by calling chat_fn with NO tools exposed - the model
    can't call a tool even if it wanted to, so this always ends in a plain reply, and
    it's a genuine context-aware message rather than a canned string."""
    route_decision = router.route(session)
    if route_decision.kind == router.CLARIFY and session.intent in {None, Intent.OTHER}:
        return CLARIFY_FALLBACK_REPLY, False, "clarify_template"
    if route_decision.kind == router.KNOWLEDGE_FLOW and knowledge.needs_scope_decision(session):
        return KNOWLEDGE_SCOPE_FALLBACK_REPLY, False, "knowledge_scope_template"
    hint = build_state_hint(session, record, route_decision)
    if session.outcome is not None and session.outcome.status in TERMINAL_STATUSES:
        final_reply_hint = (
            "Current stage: produce one short customer-facing reply for the state above. "
            "Do not ask the customer to rephrase; the deterministic system has enough "
            "state for you to communicate the outcome or handoff."
        )
        result = chat_fn(
            working_messages + [{"role": "system", "content": hint}, {"role": "system", "content": final_reply_hint}]
        )
        if result.text:
            return result.text, False, "state_aware_no_tool_reply"
        if session.outcome.status == OutcomeStatus.HUMAN_HANDOFF:
            return "A human agent will follow up with you about this.", False, "deterministic_handoff_template"
        return GENERIC_FALLBACK_REPLY, True, "generic_empty_reply_fallback"

    fallback_hint = (
        "Current stage: you were unable to produce a state-appropriate plain reply after "
        "several tool calls this turn. Apologize briefly, short and plain, and ask the "
        "customer to rephrase or clarify what they need - do not promise a follow-up you "
        "cannot deliver."
    )
    result = chat_fn(
        working_messages + [{"role": "system", "content": hint}, {"role": "system", "content": fallback_hint}]
    )
    return result.text or GENERIC_FALLBACK_REPLY, True, "generic_rephrase_fallback"


def _tool_choice_for(session: Session, route_decision: router.RouteDecision) -> dict | None:
    if route_decision.kind == router.CLARIFY:
        return {"type": "function", "function": {"name": "classify_intent"}}
    if route_decision.kind == router.KNOWLEDGE_FLOW and knowledge.needs_scope_decision(session):
        return {"type": "function", "function": {"name": "classify_knowledge_scope"}}
    return None


def _apply_output_guardrail(
    session: Session,
    reply: str,
    chat_fn,
    guardrail_engine: GuardrailEngine,
) -> str:
    """Validate the finished draft without giving the rail any authority over state.

    The failed draft remains represented only by its event hash/reason codes; the
    customer-visible session message is replaced by a corrected reply or a
    deterministic safe fallback.
    """
    if guardrail_engine.policy.output_mode == "off":
        return reply
    violations = guardrail_engine.record_output_validation(session, reply)
    if violations and guardrail_engine.policy.output_mode == "enforce":
        correction = (
            "Rewrite your immediately previous customer reply. It violated these customer-safety rules: "
            f"{', '.join(violations)}. Do not disclose a protected account fact, claim an unperformed "
            "lookup/action, repeat an internal source ID, or quote policy text verbatim. Give one short "
            "plain reply consistent with the authoritative state."
        )
        retry = chat_fn(session.messages + [{"role": "system", "content": correction}]).text
        retry_violations = guardrail_engine.record_output_validation(session, retry)
        if retry and not retry_violations:
            reply = retry
            guardrail_engine._event(
                session, stage="output", rule_id="output_correction", action="retry_pass",
                reason_codes=violations,
            )
        else:
            reply = guardrail_engine.fallback_reply(session)
            guardrail_engine._event(
                session, stage="output", rule_id="output_correction", action="deterministic_fallback",
                reason_codes=retry_violations or violations,
            )
    return reply


def handle_turn(
    session: Session,
    record: CustomerRecord,
    user_message: str,
    chat_fn=llm.chat,
    guardrail_engine: GuardrailEngine | None = None,
    preprocessed_input: bool = False,
) -> tuple[str, Session, list]:
    guardrail_engine = guardrail_engine or GuardrailEngine()
    if not preprocessed_input:
        session.pending_guardrail_instruction = ""
        session.pending_pan_warning = False
        user_message = guardrail_engine.prepare_input(session, user_message)
    session.turn_count += 1
    session.messages.append({"role": "user", "content": user_message})
    _update_outcome(session, record)

    working_messages = [{"role": "system", "content": prompts.SYSTEM_PROMPT}]
    if session.pending_guardrail_instruction:
        working_messages.append({"role": "system", "content": session.pending_guardrail_instruction})
    working_messages += list(session.messages)

    reply = ""
    last_nonempty_text = ""
    for _ in range(MAX_TOOL_ROUNDS):
        route_decision = router.route(session)
        hint = build_state_hint(session, record, route_decision)
        available_tools = tools_mod.available_tools_for(session, route_decision)
        tool_choice = _tool_choice_for(session, route_decision)
        result = chat_fn(
            working_messages + [{"role": "system", "content": hint}],
            tools=available_tools or None,
            tool_choice=tool_choice,
        )

        if result.text:
            last_nonempty_text = result.text

        if not result.tool_calls:
            if route_decision.kind == router.CLARIFY and session.intent in {None, Intent.OTHER}:
                reply = CLARIFY_FALLBACK_REPLY
                _record_forced_reply_event(
                    session,
                    "required_tool_missing",
                    route_decision,
                    "clarify_template",
                    tool_round_budget_exhausted=False,
                    customer_visible_fallback=False,
                )
            elif route_decision.kind == router.KNOWLEDGE_FLOW and knowledge.needs_scope_decision(session):
                reply = KNOWLEDGE_SCOPE_FALLBACK_REPLY
                _record_forced_reply_event(
                    session,
                    "required_tool_missing",
                    route_decision,
                    "knowledge_scope_template",
                    tool_round_budget_exhausted=False,
                    customer_visible_fallback=False,
                )
            elif result.text:
                reply = result.text
            elif last_nonempty_text:
                # The model's real reply arrived bundled with an earlier tool call in
                # this same turn (e.g. classify_intent + a verification question in one
                # completion) and would otherwise be silently dropped, leaving the
                # customer with a blank message - recover it instead. Recorded in the
                # audit trail (Session.recovered_reply_turns) for visibility.
                reply = last_nonempty_text
                session.recovered_reply_turns.append(session.turn_count)
            else:
                # No text anywhere this turn - a genuine degenerate response, not a
                # recoverable one. Force one the same way tool-round exhaustion does.
                reply, customer_visible_fallback, reply_strategy = _force_plain_reply(
                    session, record, working_messages, chat_fn
                )
                _record_forced_reply_event(
                    session,
                    "empty_model_reply",
                    route_decision,
                    reply_strategy,
                    tool_round_budget_exhausted=False,
                    customer_visible_fallback=customer_visible_fallback,
                )
            break

        working_messages.append(
            {
                "role": "assistant",
                "content": result.text or None,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)},
                        **({"extra_content": tc.extra_content} if tc.extra_content else {}),
                    }
                    for tc in result.tool_calls
                ],
            }
        )

        for tc in result.tool_calls:
            tool_result = _dispatch_tool_call(session, record, tc, available_tools)
            working_messages.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps(tool_result)})

        _update_outcome(session, record)
    else:
        # Tool-round budget exhausted without a plain reply. Recorded in the audit
        # trail so it's visible for debugging and countable separately from whether
        # the customer actually saw a generic fallback.
        route_decision = router.route(session)
        session.tool_round_budget_exhausted_turns.append(session.turn_count)
        reply, customer_visible_fallback, reply_strategy = _force_plain_reply(session, record, working_messages, chat_fn)
        _record_forced_reply_event(
            session,
            "tool_round_budget_exhausted",
            route_decision,
            reply_strategy,
            tool_round_budget_exhausted=True,
            customer_visible_fallback=customer_visible_fallback,
        )

    # Add the original draft so the correction retry can revise it in context,
    # then replace it with the only customer-visible reply.
    session.messages.append({"role": "assistant", "content": reply})
    reply = _apply_output_guardrail(session, reply, chat_fn, guardrail_engine)
    if session.pending_pan_warning:
        reply = PAN_WARNING + reply
    session.messages[-1]["content"] = reply
    session.pending_guardrail_instruction = ""
    session.pending_pan_warning = False
    return reply, session, session.actions
