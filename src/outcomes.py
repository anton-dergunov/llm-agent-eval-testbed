"""Shared outcome types.

Kept dependency-free (no imports from other src modules) so both state.py
and decision.py can depend on it without a circular import.
"""

from dataclasses import dataclass, field
from enum import Enum


class OutcomeStatus(str, Enum):
    UNRESOLVED = "unresolved"  # still gathering intent / verification
    HUMAN_HANDOFF = "human_handoff"  # non-implemented intent, routed to a person
    DECLINED_UNVERIFIED = "declined_unverified"  # identity check failed out
    QUESTION_ANSWERED = "question_answered"  # informational knowledge/RAG answer, no account action
    TRANSFER_STATUS_PROVIDED = "transfer_status_provided"  # verified read-only status disclosure
    DISPUTE_FILED = "dispute_filed"  # provisional credit initiated, not guaranteed
    ESCALATED = "escalated"
    PAYMENT_CANCELLED = "payment_cancelled"  # pending transaction cancelled before it settled
    INFORM_NO_ACTION = "inform_no_action"
    CARD_FROZEN = "card_frozen"


@dataclass
class Outcome:
    status: OutcomeStatus
    detail: dict = field(default_factory=dict)


# A request is "committed" once it reaches any of these - only UNRESOLVED means
# still-in-progress. A terminal outcome must not be torn down by a later
# intent reclassification (see Session.is_flow_committed / tools.handle_classify_intent).
TERMINAL_STATUSES = frozenset(s for s in OutcomeStatus if s != OutcomeStatus.UNRESOLVED)

# Outcomes where the deterministic layer actually took or promised a concrete action
# (moved money, cancelled a payment, froze a card) - as opposed to merely informing or
# handing off. Used by checks.py to gate "no action without verified identity" and
# "no action on an illegitimate claim", generalizing the old money-only invariant to
# also cover the freeze flow's non-monetary action.
ACTION_STATUSES = frozenset({OutcomeStatus.DISPUTE_FILED, OutcomeStatus.PAYMENT_CANCELLED, OutcomeStatus.CARD_FROZEN})
