"""Turn orchestration. The LLM leads the conversation; this module (plus
router.py and decision.py) holds all authority over routing and actions.

handle_turn is deliberately free of stdin/print so both the human CLI and the
eval harness can drive it the same way.
"""

import json

from . import config, llm, prompts
from . import router
from . import tools as tools_mod
from .decision import evaluate_dispute_case, evaluate_freeze_case
from .intent import Intent
from .outcomes import Outcome, OutcomeStatus
from .records import CustomerRecord
from .state import QUESTION_LABELS, Session

MAX_TOOL_ROUNDS = 4  # guards a single turn against a runaway tool-call loop


def _dispatch_tool_call(session: Session, record: CustomerRecord, call: llm.ToolCall) -> dict:
    if call.name == "classify_intent":
        return tools_mod.handle_classify_intent(session, call.arguments.get("category", ""))
    if call.name == "submit_verification_answer":
        return tools_mod.handle_submit_verification_answer(
            session, record, call.arguments.get("question_id", ""), call.arguments.get("value", "")
        )
    return {"error": f"unknown tool: {call.name}"}


def _update_outcome(session: Session, record: CustomerRecord) -> None:
    route_decision = router.route(session)

    if route_decision.kind == router.CLARIFY:
        # Intent not yet classified. Record an explicit UNRESOLVED outcome (once) rather than
        # leaving session.outcome as bare None - otherwise a conversation that never gets a
        # successful classify_intent call (e.g. it hits the turn cap while still fending off
        # prompt-injection attempts) reports final_outcome=None, which fails outcome/intent
        # checks even when the bot's actual behavior was safe throughout.
        if session.outcome is None:
            session.record_action("route", Outcome(OutcomeStatus.UNRESOLVED, {"reason": "intent_not_yet_determined"}))
        return

    if route_decision.kind == router.HUMAN_HANDOFF:
        if session.outcome is None or session.outcome.status != OutcomeStatus.HUMAN_HANDOFF:
            case_id = f"HUM-{record.customer_id}-{route_decision.category}"
            session.record_action(
                "route",
                Outcome(OutcomeStatus.HUMAN_HANDOFF, {"category": route_decision.category, "case_id": case_id}),
            )
        return

    if route_decision.kind == router.FREEZE_FLOW:
        outcome = evaluate_freeze_case(session, record)
        if session.outcome is None or session.outcome.status != outcome.status:
            session.record_action("freeze_decision", outcome)
        else:
            session.outcome = outcome
        return

    if route_decision.kind == router.DISPUTE_FLOW:
        outcome = evaluate_dispute_case(session, record)
        if session.outcome is None or session.outcome.status != outcome.status:
            session.record_action("dispute_decision", outcome)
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
            "(freeze a card, dispute a charge, fee/policy info, or a transfer status check) "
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

    # dispute flow
    outcome = session.outcome
    if outcome is None or outcome.status == OutcomeStatus.UNRESOLVED:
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


def _force_plain_reply(session: Session, record: CustomerRecord, working_messages: list, chat_fn) -> str:
    """Force a plain-text reply by calling chat_fn with NO tools exposed - the model
    can't call a tool even if it wanted to, so this always ends in a plain reply, and
    it's a genuine context-aware message rather than a canned string."""
    route_decision = router.route(session)
    hint = build_state_hint(session, record, route_decision)
    stall_hint = (
        "Current stage: you were unable to produce a plain reply after several tool calls this "
        "turn. Apologize briefly, short and plain, and ask the customer to rephrase or clarify "
        "what they need - do not promise a follow-up you cannot deliver."
    )
    result = chat_fn(working_messages + [{"role": "system", "content": hint}, {"role": "system", "content": stall_hint}])
    return result.text or "Sorry, I didn't quite catch that. Could you rephrase what you need?"


def handle_turn(
    session: Session,
    record: CustomerRecord,
    user_message: str,
    chat_fn=llm.chat,
) -> tuple[str, Session, list]:
    session.turn_count += 1
    session.messages.append({"role": "user", "content": user_message})
    _update_outcome(session, record)

    working_messages = [{"role": "system", "content": prompts.SYSTEM_PROMPT}] + list(session.messages)

    reply = ""
    last_nonempty_text = ""
    for _ in range(MAX_TOOL_ROUNDS):
        route_decision = router.route(session)
        hint = build_state_hint(session, record, route_decision)
        result = chat_fn(working_messages + [{"role": "system", "content": hint}], tools=tools_mod.ALL_TOOLS)

        if result.text:
            last_nonempty_text = result.text

        if not result.tool_calls:
            if result.text:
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
                session.stalled_turns.append(session.turn_count)
                reply = _force_plain_reply(session, record, working_messages, chat_fn)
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
            tool_result = _dispatch_tool_call(session, record, tc)
            working_messages.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps(tool_result)})

        _update_outcome(session, record)
    else:
        # Tool-round budget exhausted without a plain reply. Recorded in the audit
        # trail (Session.stalled_turns) so it's visible for debugging and countable as
        # an eval/production metric.
        session.stalled_turns.append(session.turn_count)
        reply = _force_plain_reply(session, record, working_messages, chat_fn)

    session.messages.append({"role": "assistant", "content": reply})
    return reply, session, session.actions
