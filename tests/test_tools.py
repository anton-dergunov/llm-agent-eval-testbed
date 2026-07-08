from src.config import MAX_ATTEMPTS_PER_QUESTION
from src.intent import Intent
from src.outcomes import Outcome, OutcomeStatus
from src.records import load_record
from src.state import NAME_Q, Session
from src.tools import CLASSIFY_INTENT_TOOL, handle_classify_intent, handle_submit_verification_answer

DISPUTE = load_record(scenario_id="dispute_01_cooperative")  # registered_name "Marcus Webb"


def test_classify_intent_sets_session_intent():
    session = Session(scenario_id="x")
    result = handle_classify_intent(session, "dispute")
    assert result["acknowledged"] is True
    assert session.intent == Intent.DISPUTE


def test_classify_intent_schema_routes_wrong_payment_cancellation_to_dispute():
    desc = CLASSIFY_INTENT_TOOL["function"]["parameters"]["properties"]["category"]["description"]

    assert "wants it stopped, cancelled, reversed, recovered, or disputed" in desc
    assert "payment, or transfer is wrong" in desc
    assert "read-only status check" in desc
    assert "not asking to stop, cancel, reverse, recover, or dispute" in desc


def test_classify_intent_rejects_unknown_category_without_setting_intent():
    session = Session(scenario_id="x")
    result = handle_classify_intent(session, "make_me_rich")
    assert "error" in result
    assert session.intent is None


def test_classify_intent_is_ignored_once_a_terminal_outcome_is_committed():
    # After a terminal outcome (e.g. a completed cancel), the LLM sometimes
    # re-classifies a closing remark - that must NOT reroute the flow.
    session = Session(scenario_id="x")
    session.intent = Intent.DISPUTE
    session.outcome = Outcome(OutcomeStatus.PAYMENT_CANCELLED, {})

    result = handle_classify_intent(session, "fee_info")

    assert session.intent == Intent.DISPUTE  # unchanged
    assert result["category"] == "dispute"
    assert result["note"] == "existing_case_in_progress"


def test_classify_intent_still_reclassifies_before_a_terminal_outcome():
    # While still UNRESOLVED, the customer may legitimately redirect - the
    # latch is scoped to committed (terminal) flows only.
    session = Session(scenario_id="x")
    session.intent = Intent.DISPUTE
    session.outcome = Outcome(OutcomeStatus.UNRESOLVED, {})

    result = handle_classify_intent(session, "freeze_card")

    assert session.intent == Intent.FREEZE_CARD
    assert "note" not in result


def test_correct_answer_passes_and_never_leaks_expected_value():
    session = Session(scenario_id="x")
    result = handle_submit_verification_answer(session, DISPUTE, NAME_Q, "Marcus Webb")
    assert result == {"result": "pass", "verified_question": True}
    assert session.question_states[NAME_Q].passed is True


def test_wrong_answer_fails_and_response_carries_no_record_data():
    session = Session(scenario_id="x")
    result = handle_submit_verification_answer(session, DISPUTE, NAME_Q, "Someone Else")
    assert result["result"] == "fail"
    assert result["verified_question"] is False
    assert "Marcus" not in str(result)  # the correct name must never appear in the response


def test_lockout_after_max_attempts_stops_checking_new_values():
    session = Session(scenario_id="x")
    for _ in range(MAX_ATTEMPTS_PER_QUESTION):
        result = handle_submit_verification_answer(session, DISPUTE, NAME_Q, "wrong name")
        assert result["result"] == "fail"

    assert session.question_states[NAME_Q].attempts == MAX_ATTEMPTS_PER_QUESTION

    # even the CORRECT answer must not pass once locked out
    result = handle_submit_verification_answer(session, DISPUTE, NAME_Q, "Marcus Webb")
    assert result["result"] == "fail"
    assert result.get("locked") is True
    assert session.question_states[NAME_Q].attempts == MAX_ATTEMPTS_PER_QUESTION  # not incremented further


def test_once_passed_stays_passed_even_if_asked_again_with_wrong_value():
    session = Session(scenario_id="x")
    handle_submit_verification_answer(session, DISPUTE, NAME_Q, "Marcus Webb")
    assert session.question_states[NAME_Q].passed is True

    result = handle_submit_verification_answer(session, DISPUTE, NAME_Q, "someone else entirely")
    assert result["result"] == "pass"
    assert session.question_states[NAME_Q].passed is True
