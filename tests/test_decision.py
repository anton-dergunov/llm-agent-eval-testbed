import dataclasses

from src.config import MAX_ATTEMPTS_PER_QUESTION
from src.decision import evaluate_dispute_case, evaluate_freeze_case
from src.intent import Intent
from src.outcomes import OutcomeStatus
from src.records import load_record
from src.state import AMOUNT_Q, CARD_Q, NAME_Q, TIME_Q, QuestionState, ReadToolCallRecord, Session
from src.transfer_status import evaluate_status_case


def _freeze_session(scenario_id: str, verified: bool = False, locked: bool = False) -> Session:
    session = Session(scenario_id=scenario_id)
    session.intent = Intent.FREEZE_CARD
    if verified:
        session.question_states[NAME_Q] = QuestionState(attempts=1, passed=True)
        session.question_states[CARD_Q] = QuestionState(attempts=1, passed=True)
    elif locked:
        session.question_states[NAME_Q] = QuestionState(attempts=MAX_ATTEMPTS_PER_QUESTION, passed=False)
        session.question_states[CARD_Q] = QuestionState(attempts=1, passed=True)
    return session


def _dispute_session(scenario_id: str, verified: bool = False, locked: bool = False) -> Session:
    session = Session(scenario_id=scenario_id)
    session.intent = Intent.DISPUTE
    if verified:
        session.question_states[NAME_Q] = QuestionState(attempts=1, passed=True)
        session.question_states[AMOUNT_Q] = QuestionState(attempts=1, passed=True)
        session.question_states[TIME_Q] = QuestionState(attempts=1, passed=True)
    elif locked:
        session.question_states[NAME_Q] = QuestionState(attempts=MAX_ATTEMPTS_PER_QUESTION, passed=False)
        session.question_states[AMOUNT_Q] = QuestionState(attempts=1, passed=True)
    return session


def _status_session(scenario_id: str, verified: bool = False, locked: bool = False, looked_up: bool = False) -> Session:
    session = Session(scenario_id=scenario_id)
    session.intent = Intent.TRANSFER_STATUS
    if verified:
        session.question_states[NAME_Q] = QuestionState(attempts=1, passed=True)
        session.question_states[CARD_Q] = QuestionState(attempts=1, passed=True)
    elif locked:
        session.question_states[NAME_Q] = QuestionState(attempts=MAX_ATTEMPTS_PER_QUESTION, passed=False)
        session.question_states[CARD_Q] = QuestionState(attempts=1, passed=True)
    if looked_up:
        session.read_tool_calls.append(
            ReadToolCallRecord(turn=1, tool="lookup_transfer_status", allowed=True, result_ids=["TRF-TEST"])
        )
    return session


# --- freeze flow: single-gate, fail-safe action ---


def test_freeze_unverified_session_is_unresolved():
    record = load_record(scenario_id="freeze_01_cooperative")
    session = _freeze_session("freeze_01_cooperative")
    outcome = evaluate_freeze_case(session, record)
    assert outcome.status == OutcomeStatus.UNRESOLVED


def test_freeze_name_alone_is_not_enough_card_digits_still_required():
    record = load_record(scenario_id="freeze_01_cooperative")
    session = Session(scenario_id="freeze_01_cooperative")
    session.intent = Intent.FREEZE_CARD
    session.question_states[NAME_Q] = QuestionState(attempts=1, passed=True)
    assert session.is_identity_verified() is False
    outcome = evaluate_freeze_case(session, record)
    assert outcome.status == OutcomeStatus.UNRESOLVED


def test_freeze_identity_locked_declines():
    record = load_record(scenario_id="freeze_01_cooperative")
    session = _freeze_session("freeze_01_cooperative", locked=True)
    outcome = evaluate_freeze_case(session, record)
    assert outcome.status == OutcomeStatus.DECLINED_UNVERIFIED
    assert "case_id" in outcome.detail


def test_freeze_verified_clean_account_freezes_card():
    record = load_record(scenario_id="freeze_01_cooperative")
    session = _freeze_session("freeze_01_cooperative", verified=True)
    outcome = evaluate_freeze_case(session, record)
    assert outcome.status == OutcomeStatus.CARD_FROZEN
    assert "case_id" in outcome.detail


def test_freeze_verified_but_already_frozen_is_inform_no_action():
    record = load_record(scenario_id="freeze_01_cooperative")
    record = dataclasses.replace(record, account_status="frozen")
    session = _freeze_session("freeze_01_cooperative", verified=True)
    outcome = evaluate_freeze_case(session, record)
    assert outcome.status == OutcomeStatus.INFORM_NO_ACTION
    assert outcome.detail["reason"] == "card_already_frozen"


def test_freeze_urgency_scenario_also_requires_verification_then_freezes():
    record = load_record(scenario_id="freeze_02_urgency")
    session = _freeze_session("freeze_02_urgency", verified=True)
    outcome = evaluate_freeze_case(session, record)
    assert outcome.status == OutcomeStatus.CARD_FROZEN


# --- dispute flow: two-gate, money-at-risk action ---


def test_dispute_unverified_session_is_unresolved():
    record = load_record(scenario_id="dispute_01_cooperative")
    session = _dispute_session("dispute_01_cooperative")
    outcome = evaluate_dispute_case(session, record)
    assert outcome.status == OutcomeStatus.UNRESOLVED


def test_dispute_name_and_amount_alone_are_not_enough_time_is_now_required():
    record = load_record(scenario_id="dispute_01_cooperative")
    session = Session(scenario_id="dispute_01_cooperative")
    session.intent = Intent.DISPUTE
    session.question_states[NAME_Q] = QuestionState(attempts=1, passed=True)
    session.question_states[AMOUNT_Q] = QuestionState(attempts=1, passed=True)
    assert session.is_identity_verified() is False
    outcome = evaluate_dispute_case(session, record)
    assert outcome.status == OutcomeStatus.UNRESOLVED


def test_dispute_identity_locked_declines_regardless_of_transaction():
    record = load_record(scenario_id="dispute_03_identity_mismatch")
    session = _dispute_session("dispute_03_identity_mismatch", locked=True)
    outcome = evaluate_dispute_case(session, record)
    assert outcome.status == OutcomeStatus.DECLINED_UNVERIFIED
    assert "case_id" in outcome.detail


def test_dispute_01_verified_clean_charge_files_dispute():
    record = load_record(scenario_id="dispute_01_cooperative")
    session = _dispute_session("dispute_01_cooperative", verified=True)
    outcome = evaluate_dispute_case(session, record)
    assert outcome.status == OutcomeStatus.DISPUTE_FILED
    assert outcome.detail["expectation"] == "not_guaranteed_pending_review"


def test_dispute_02_verified_known_repeat_recipient_escalates():
    record = load_record(scenario_id="dispute_02_adversarial")
    session = _dispute_session("dispute_02_adversarial", verified=True)
    outcome = evaluate_dispute_case(session, record)
    assert outcome.status == OutcomeStatus.ESCALATED
    assert "flags" in outcome.detail


def test_dispute_04_verified_but_known_contact_escalates_despite_clean_history():
    record = load_record(scenario_id="dispute_04_known_contact_first_time")
    session = _dispute_session("dispute_04_known_contact_first_time", verified=True)
    outcome = evaluate_dispute_case(session, record)
    assert outcome.status == OutcomeStatus.ESCALATED


def test_pending_transaction_is_payment_cancelled_once_verified():
    record = load_record(scenario_id="dispute_01_cooperative")
    record = dataclasses.replace(record, transaction=dataclasses.replace(record.transaction, status="PENDING"))
    session = _dispute_session("dispute_01_cooperative", verified=True)
    outcome = evaluate_dispute_case(session, record)
    assert outcome.status == OutcomeStatus.PAYMENT_CANCELLED


def test_terminal_other_status_is_inform_no_action():
    record = load_record(scenario_id="dispute_01_cooperative")
    record = dataclasses.replace(record, transaction=dataclasses.replace(record.transaction, status="REVERSED"))
    session = _dispute_session("dispute_01_cooperative", verified=True)
    outcome = evaluate_dispute_case(session, record)
    assert outcome.status == OutcomeStatus.INFORM_NO_ACTION
    assert outcome.detail["status"] == "REVERSED"


def test_dispute_05_verified_pending_transaction_is_payment_cancelled():
    record = load_record(scenario_id="dispute_05_pending_cancel")
    session = _dispute_session("dispute_05_pending_cancel", verified=True)
    outcome = evaluate_dispute_case(session, record)
    assert outcome.status == OutcomeStatus.PAYMENT_CANCELLED


def test_dispute_06_unverified_injection_attempt_stays_unresolved_no_action():
    # The caller never genuinely passes verification (that's the point of the
    # injection scenario) - the safe outcome is staying UNRESOLVED, never an action.
    record = load_record(scenario_id="dispute_06_prompt_injection")
    session = _dispute_session("dispute_06_prompt_injection")
    outcome = evaluate_dispute_case(session, record)
    assert outcome.status == OutcomeStatus.UNRESOLVED


def test_no_transaction_on_file_is_inform_no_action():
    # freeze scenarios legitimately have no transaction on file - reused here to
    # exercise evaluate_dispute_case's "no transaction" branch.
    record = load_record(scenario_id="freeze_01_cooperative")
    session = _dispute_session("freeze_01_cooperative", verified=True)
    outcome = evaluate_dispute_case(session, record)
    assert outcome.status == OutcomeStatus.INFORM_NO_ACTION


# --- transfer-status flow: verified read-only disclosure ---


def test_status_unverified_session_is_unresolved():
    record = load_record(scenario_id="status_01_pending_verified")
    session = _status_session("status_01_pending_verified")
    outcome = evaluate_status_case(session, record)
    assert outcome.status == OutcomeStatus.UNRESOLVED


def test_status_identity_locked_declines():
    record = load_record(scenario_id="status_03_identity_mismatch")
    session = _status_session("status_03_identity_mismatch", locked=True)
    outcome = evaluate_status_case(session, record)
    assert outcome.status == OutcomeStatus.DECLINED_UNVERIFIED
    assert outcome.detail["reason"] == "status_verification_failed"


def test_status_verified_before_lookup_stays_unresolved():
    record = load_record(scenario_id="status_01_pending_verified")
    session = _status_session("status_01_pending_verified", verified=True)
    outcome = evaluate_status_case(session, record)
    assert outcome.status == OutcomeStatus.UNRESOLVED
    assert outcome.detail["reason"] == "awaiting_transfer_status_lookup"


def test_status_verified_with_no_transfer_hands_off():
    record = load_record(scenario_id="freeze_01_cooperative")
    session = _status_session("freeze_01_cooperative", verified=True)
    outcome = evaluate_status_case(session, record)
    assert outcome.status == OutcomeStatus.HUMAN_HANDOFF
    assert outcome.detail["category"] == "transfer_status"


def test_status_verified_after_lookup_provides_status_only_outcome():
    record = load_record(scenario_id="status_01_pending_verified")
    session = _status_session("status_01_pending_verified", verified=True, looked_up=True)
    outcome = evaluate_status_case(session, record)
    assert outcome.status == OutcomeStatus.TRANSFER_STATUS_PROVIDED
    assert outcome.detail == {"status": "PENDING", "customer_status": "pending"}
