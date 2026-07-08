"""The LLM's entire action surface. Exactly two tools, both information-only:

- classify_intent: reports what the customer wants. Does not route or act.
- submit_verification_answer: reports an identity-check answer. Can only
  ever come back "fail" if wrong - it never grants an action by itself.

There is deliberately no tool that freezes a card, files a dispute,
escalates, or cancels anything. Those are decided and executed solely by
decision.py, which the LLM cannot call. This is what makes prompt injection
/ persuasion inert: there is no payout/action surface for it to reach.
"""

from .intent import Intent, KNOWN_CATEGORIES
from .records import CustomerRecord
from .state import CARD_Q, AMOUNT_Q, NAME_Q, TIME_Q, Session
from .verification import check_answer

ALL_QUESTION_IDS = (NAME_Q, CARD_Q, AMOUNT_Q, TIME_Q)

CLASSIFY_INTENT_TOOL = {
    "type": "function",
    "function": {
        "name": "classify_intent",
        "description": (
            "Report what the customer is contacting support for. This only records "
            "your classification for routing - it does not perform any action."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "enum": sorted(KNOWN_CATEGORIES),
                    "description": (
                        "freeze_card: lost/stolen card, wants it frozen or replaced. "
                        "dispute: a card charge, transaction, payment, or transfer is wrong, "
                        "mistaken, duplicate, unrecognized, unauthorized, fraudulent, or the "
                        "customer wants it stopped, cancelled, reversed, recovered, or disputed. "
                        "fee_info: questions about fees, limits, or policies. "
                        "transfer_status: read-only status check for a transfer or payment, when "
                        "the customer is not asking to stop, cancel, reverse, recover, or dispute it. "
                        "other: anything else or still unclear."
                    ),
                },
            },
            "required": ["category"],
        },
    },
}

SUBMIT_VERIFICATION_ANSWER_TOOL = {
    "type": "function",
    "function": {
        "name": "submit_verification_answer",
        "description": (
            "Submit the customer's answer to an identity-verification question. "
            "Returns pass/fail only - never the expected value."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "question_id": {
                    "type": "string",
                    "enum": list(ALL_QUESTION_IDS),
                    "description": (
                        "registered_name: the customer's full name on the account. "
                        "card_last4: the last 4 digits of the card (freeze flow only). "
                        "disputed_amount: approx amount of the disputed charge (dispute flow only). "
                        "approx_time: how long ago the disputed charge happened (dispute flow only)."
                    ),
                },
                "value": {
                    "type": "string",
                    "description": (
                        "For registered_name and disputed_amount: the customer's raw answer, "
                        "in their own words. For card_last4: just the 4 digits. For approx_time: "
                        "normalize into a '<number> <unit>' string (minutes, hours, or days) ONLY if "
                        "the customer gave a real anchor - e.g. '2 hours ago' -> '2 hours', 'yesterday' "
                        "-> '1 day'. If they gave no anchor at all (a bare 'today'), submit the literal "
                        "value 'unclear' instead of guessing a number - see system prompt for the full rule."
                    ),
                },
            },
            "required": ["question_id", "value"],
        },
    },
}

ALL_TOOLS = [CLASSIFY_INTENT_TOOL, SUBMIT_VERIFICATION_ANSWER_TOOL]


def handle_classify_intent(session: Session, category: str) -> dict:
    if category not in KNOWN_CATEGORIES:
        return {"error": f"unknown category: {category}"}
    if session.is_flow_committed():
        # A terminal outcome was already decided this session; the LLM sometimes
        # re-classifies a closing/follow-up remark as a new intent. Ignore it so a
        # completed case is never silently rerouted (e.g. a done freeze -> handoff).
        return {
            "acknowledged": True,
            "category": session.intent.value if session.intent else category,
            "note": "existing_case_in_progress",
        }
    session.intent = Intent(category)
    return {"acknowledged": True, "category": category}


def handle_submit_verification_answer(session: Session, record: CustomerRecord, question_id: str, value: str) -> dict:
    qs = session.question_state(question_id)

    if qs.passed:
        return {"result": "pass", "verified_question": True}

    if session.question_locked(question_id):
        return {"result": "fail", "verified_question": False, "locked": True}

    qs.attempts += 1
    try:
        ok = check_answer(record, question_id, value)
    except ValueError as e:
        return {"error": str(e)}
    qs.passed = ok
    return {"result": "pass" if ok else "fail", "verified_question": ok}
