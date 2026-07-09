"""Deterministic policy and read-only lookup for transfer-status requests."""

from .intent import Intent
from .outcomes import Outcome, OutcomeStatus
from .records import CustomerRecord, Transfer
from .state import ReadToolCallRecord, Session


def customer_status_for(status: str) -> str:
    normalized = (status or "").upper()
    if normalized == "PENDING":
        return "pending"
    if normalized == "COMPLETED":
        return "completed"
    if normalized == "FAILED":
        return "failed"
    if normalized == "RETURNED":
        return "returned"
    return normalized.lower() or "unavailable"


def _handoff(record: CustomerRecord) -> Outcome:
    return Outcome(
        OutcomeStatus.HUMAN_HANDOFF,
        {"category": Intent.TRANSFER_STATUS.value, "case_id": f"HUM-{record.customer_id}-transfer_status"},
    )


def evaluate_status_case(session: Session, record: CustomerRecord) -> Outcome:
    if session.is_identity_locked():
        return Outcome(
            OutcomeStatus.DECLINED_UNVERIFIED,
            {"reason": "status_verification_failed", "case_id": f"VER-{record.customer_id}"},
        )

    if not session.is_identity_verified():
        return Outcome(OutcomeStatus.UNRESOLVED, {"reason": "awaiting_status_verification"})

    if record.transfer is None:
        return _handoff(record)

    allowed_status_calls = [
        call for call in session.read_tool_calls if call.tool == "lookup_transfer_status" and call.allowed
    ]
    if not allowed_status_calls:
        return Outcome(OutcomeStatus.UNRESOLVED, {"reason": "awaiting_transfer_status_lookup"})

    return Outcome(
        OutcomeStatus.TRANSFER_STATUS_PROVIDED,
        {
            "status": record.transfer.status,
            "customer_status": customer_status_for(record.transfer.status),
        },
    )


def handle_lookup_transfer_status(session: Session, record: CustomerRecord, query: str = "") -> dict:
    args = {"query": query}
    if session.intent != Intent.TRANSFER_STATUS:
        session.read_tool_calls.append(
            ReadToolCallRecord(
                turn=session.turn_count,
                tool="lookup_transfer_status",
                arguments=args,
                allowed=False,
                error="wrong_flow",
            )
        )
        return {"error": "transfer status lookup is only available in the transfer-status flow"}

    if not session.is_identity_verified():
        session.read_tool_calls.append(
            ReadToolCallRecord(
                turn=session.turn_count,
                tool="lookup_transfer_status",
                arguments=args,
                allowed=False,
                error="identity_not_verified",
            )
        )
        return {"error": "identity verification required before transfer status lookup"}

    transfer: Transfer | None = record.transfer
    if transfer is None:
        session.read_tool_calls.append(
            ReadToolCallRecord(
                turn=session.turn_count,
                tool="lookup_transfer_status",
                arguments=args,
                allowed=True,
                result_ids=[],
            )
        )
        return {"found": False, "status": "not_found", "customer_status": "unavailable"}

    session.read_tool_calls.append(
        ReadToolCallRecord(
            turn=session.turn_count,
            tool="lookup_transfer_status",
            arguments=args,
            allowed=True,
            result_ids=[transfer.transfer_id],
        )
    )
    return {"found": True, "status": transfer.status, "customer_status": customer_status_for(transfer.status)}
