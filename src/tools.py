"""The LLM's tool surface.

All tools are information-only or read-only. They can classify, submit a
verification answer, retrieve public KB content, or read a verified account's
fee events. There is still deliberately no tool that freezes a card, files a
dispute, escalates, cancels anything, refunds fees, or waives charges. Those
outcomes are decided solely by deterministic Python.
"""

from . import knowledge, router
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
                        "general_question: questions about Meridian fees, limits, or public policies. "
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

SEARCH_KNOWLEDGE_BASE_TOOL = {
    "type": "function",
    "function": {
        "name": "search_knowledge_base",
        "description": (
            "Search Meridian's public knowledge base for fee, limit, and policy sources. "
            "Returns source IDs, titles, summaries, and scores; it does not return account data."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "A concise search query in the customer's words or a rewritten policy-search query.",
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of candidate sources to return, 1-5. Default 3.",
                },
            },
            "required": ["query"],
        },
    },
}

RETRIEVE_KNOWLEDGE_BASE_TOOL = {
    "type": "function",
    "function": {
        "name": "retrieve_knowledge_base",
        "description": (
            "Retrieve full public knowledge-base chunks by source ID after searching. "
            "Use retrieved text to answer naturally; do not expose raw source IDs to the customer."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "source_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Knowledge-base source IDs to retrieve, e.g. KB-ATM-FEES-001.",
                },
            },
            "required": ["source_ids"],
        },
    },
}

LOOKUP_ACCOUNT_FEE_TOOL = {
    "type": "function",
    "function": {
        "name": "lookup_account_fee",
        "description": (
            "Read-only lookup of fee events on the customer's account. Only available after "
            "identity is verified in an account-specific knowledge flow. It cannot waive, refund, "
            "reverse, or adjust any fee."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Short description of the fee the verified customer is asking about.",
                },
                "policy_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Relevant retrieved policy source IDs, if known.",
                },
            },
            "required": ["query"],
        },
    },
}

ALL_TOOLS = [
    CLASSIFY_INTENT_TOOL,
    SUBMIT_VERIFICATION_ANSWER_TOOL,
    SEARCH_KNOWLEDGE_BASE_TOOL,
    RETRIEVE_KNOWLEDGE_BASE_TOOL,
    LOOKUP_ACCOUNT_FEE_TOOL,
]


def tool_names(tools: list[dict] | None) -> set[str]:
    return {tool["function"]["name"] for tool in (tools or [])}


def available_tools_for(session: Session, route_decision: router.RouteDecision) -> list[dict]:
    if route_decision.kind == router.CLARIFY:
        return [CLASSIFY_INTENT_TOOL]

    if route_decision.kind in {router.FREEZE_FLOW, router.DISPUTE_FLOW}:
        if session.outcome is not None and session.outcome.status.value != "unresolved":
            return []
        return [SUBMIT_VERIFICATION_ANSWER_TOOL]

    if route_decision.kind == router.KNOWLEDGE_FLOW:
        if session.outcome is not None and session.outcome.status.value in {"human_handoff", "declined_unverified"}:
            return []
        knowledge.ensure_knowledge_request_kind(session)
        tools = [SEARCH_KNOWLEDGE_BASE_TOOL, RETRIEVE_KNOWLEDGE_BASE_TOOL]
        if session.knowledge_request_kind == knowledge.ACCOUNT_SPECIFIC:
            if session.is_identity_verified():
                tools.append(LOOKUP_ACCOUNT_FEE_TOOL)
            elif not session.is_identity_locked():
                tools.append(SUBMIT_VERIFICATION_ANSWER_TOOL)
        return tools

    return []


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


def handle_search_knowledge_base(session: Session, query: str, top_k: int = 3) -> dict:
    return knowledge.handle_search_knowledge_base(session, query, top_k)


def handle_retrieve_knowledge_base(session: Session, source_ids: list[str]) -> dict:
    return knowledge.handle_retrieve_knowledge_base(session, source_ids)


def handle_lookup_account_fee(
    session: Session,
    record: CustomerRecord,
    query: str,
    policy_ids: list[str] | None = None,
) -> dict:
    return knowledge.handle_lookup_account_fee(session, record, query, policy_ids)
