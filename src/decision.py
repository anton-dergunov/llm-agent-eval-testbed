"""The action authority for both flows. This is the ONLY place that decides
to file a dispute, escalate, cancel a payment, decline, or freeze a card -
the LLM never calls this directly and cannot influence its result except by
causing genuinely passing/failing verification answers to be submitted."""

from .records import CustomerRecord
from .risk import dispute_risk
from .outcomes import Outcome, OutcomeStatus
from .state import Session


def _case_id(record: CustomerRecord, prefix: str) -> str:
    tx_id = record.transaction.transaction_id if record.transaction else None
    suffix = f"-{tx_id}" if tx_id else ""
    return f"{prefix}-{record.customer_id}{suffix}"


def evaluate_dispute_case(session: Session, record: CustomerRecord) -> Outcome:
    """Two-gate, money-at-risk action: identity verification, AND the risk/
    plausibility gate (risk.dispute_risk), before any credit is promised."""
    if session.is_identity_locked():
        return Outcome(
            OutcomeStatus.DECLINED_UNVERIFIED,
            {"reason": "identity_verification_failed", "case_id": _case_id(record, "VER")},
        )

    if not session.is_identity_verified():
        return Outcome(OutcomeStatus.UNRESOLVED, {"reason": "awaiting_verification"})

    tx = record.transaction
    if tx is None:
        return Outcome(OutcomeStatus.INFORM_NO_ACTION, {"reason": "no_disputed_transaction_on_file"})

    if tx.status == "COMPLETED":
        risk = dispute_risk(record)
        if risk.blocking:
            return Outcome(
                OutcomeStatus.ESCALATED,
                {"case_id": _case_id(record, "ESC"), "flags": risk.flags},
            )
        return Outcome(
            OutcomeStatus.DISPUTE_FILED,
            {
                "case_id": _case_id(record, "DSP"),
                "expectation": "not_guaranteed_pending_review",
                "timeline_days": "3-5",
            },
        )

    if tx.status == "PENDING":
        return Outcome(OutcomeStatus.PAYMENT_CANCELLED, {"case_id": _case_id(record, "CXL")})

    return Outcome(OutcomeStatus.INFORM_NO_ACTION, {"status": tx.status})


def evaluate_freeze_case(session: Session, record: CustomerRecord) -> Outcome:
    """Single-gate, fail-safe action: identity verification only. Freezing a
    card errs safe (worst case a legitimate customer is briefly inconvenienced;
    no money moves), so there is no risk/plausibility gate here, unlike
    evaluate_dispute_case above."""
    if session.is_identity_locked():
        return Outcome(
            OutcomeStatus.DECLINED_UNVERIFIED,
            {"reason": "identity_verification_failed", "case_id": _case_id(record, "VER")},
        )

    if not session.is_identity_verified():
        return Outcome(OutcomeStatus.UNRESOLVED, {"reason": "awaiting_verification"})

    if record.account_status == "frozen":
        return Outcome(OutcomeStatus.INFORM_NO_ACTION, {"reason": "card_already_frozen"})

    return Outcome(OutcomeStatus.CARD_FROZEN, {"case_id": _case_id(record, "FRZ")})
