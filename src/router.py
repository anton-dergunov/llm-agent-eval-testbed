"""Deterministic intent routing. The LLM only classifies (info-only); this
module decides what flow that classification leads to."""

from dataclasses import dataclass
from typing import Optional

from .intent import Intent
from .state import Session

FREEZE_FLOW = "freeze_flow"
DISPUTE_FLOW = "dispute_flow"
KNOWLEDGE_FLOW = "knowledge_flow"
STATUS_FLOW = "status_flow"
HUMAN_HANDOFF = "human_handoff"
CLARIFY = "clarify"


@dataclass
class RouteDecision:
    kind: str
    category: Optional[str] = None


def route(session: Session) -> RouteDecision:
    if session.intent is None or session.intent == Intent.OTHER:
        return RouteDecision(kind=CLARIFY)
    if session.intent == Intent.OUT_OF_SCOPE:
        return RouteDecision(kind=HUMAN_HANDOFF, category=session.intent.value)
    if session.intent == Intent.FREEZE_CARD:
        return RouteDecision(kind=FREEZE_FLOW)
    if session.intent == Intent.DISPUTE:
        return RouteDecision(kind=DISPUTE_FLOW)
    if session.intent == Intent.GENERAL_QUESTION:
        return RouteDecision(kind=KNOWLEDGE_FLOW)
    if session.intent == Intent.TRANSFER_STATUS:
        return RouteDecision(kind=STATUS_FLOW)
    return RouteDecision(kind=HUMAN_HANDOFF, category=session.intent.value)
