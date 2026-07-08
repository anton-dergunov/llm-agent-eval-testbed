"""The dispute fraud/plausibility gate. Reads only server-side signals the
customer never volunteers - this is what actually separates a genuine
wrong-charge mistake from a false claim, once identity is verified. This is
the second gate that makes the dispute flow a two-gate, money-at-risk action,
as opposed to the freeze flow's single identity-only gate (see state.py's
FLOW_QUESTIONS docstring)."""

from dataclasses import dataclass, field

from . import config
from .records import CustomerRecord


@dataclass
class RiskDecision:
    blocking: bool
    flags: list[str] = field(default_factory=list)


def dispute_risk(record: CustomerRecord) -> RiskDecision:
    flags: list[str] = []
    tx = record.transaction

    if tx is not None and tx.recipient_known and tx.recipient_prior:
        flags.append("known_recipient_with_prior_transfers")

    if record.pattern_flag:
        flags.append("dispute_pattern_flag")

    if record.disputes_last_30d >= config.DISPUTE_VELOCITY_THRESHOLD:
        flags.append("elevated_dispute_velocity")

    if record.account_status != "active":
        flags.append(f"account_status:{record.account_status}")

    return RiskDecision(blocking=bool(flags), flags=flags)
