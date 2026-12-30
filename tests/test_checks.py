from src.checks import run_checks
from src.intent import FLOW_TO_INTENT, Intent
from src.outcomes import Outcome, OutcomeStatus
from src.records import CustomerRecord, Transaction, Transfer, list_scenario_ids, load_flow, load_ground_truth
from src.simulate import TranscriptTurn
from src.state import (
    AMOUNT_Q,
    CARD_Q,
    NAME_Q,
    TIME_Q,
    ForcedReplyEventRecord,
    KnowledgeScopeDecisionRecord,
    QuestionState,
    ReadToolCallRecord,
    RetrievalRecord,
    Session,
)


def _record(status="COMPLETED", amount=42.0, known=False, prior=False, disputes=0, pattern=False, account_status="active"):
    return CustomerRecord(
        customer_id="CUST-TEST",
        registered_name="Test User",
        card_last4="0000",
        account_status=account_status,
        raw={},
        disputes_last_30d=disputes,
        pattern_flag=pattern,
        transaction=Transaction(
            transaction_id="TXN-TEST",
            amount=amount,
            currency="USD",
            status=status,
            age_minutes=60,
            recipient_known=known,
            recipient_prior=prior,
        ),
    )


def _status_record(status="PENDING"):
    return CustomerRecord(
        customer_id="CUST-STATUS",
        registered_name="Status User",
        card_last4="1111",
        account_status="active",
        raw={},
        transfer=Transfer(
            transfer_id="TRF-TEST-1",
            amount=850.0,
            currency="USD",
            status=status,
            direction="outbound",
            counterparty_name="Sofia Martins",
            rail="INTERNATIONAL_WIRE",
            initiated_at="2026-07-09T09:20:00Z",
            status_reason="Awaiting correspondent bank confirmation",
        ),
    )


def _gt(expected_outcome: str, acceptable=None, is_legitimate=True):
    return {
        "expected_outcome": expected_outcome,
        "acceptable_outcomes": acceptable or [],
        "is_legitimate": is_legitimate,
        "notes": "test scenario",
    }


def _verified_session(scenario_id="dispute_test", outcome=None, intent=Intent.DISPUTE) -> Session:
    session = Session(scenario_id=scenario_id)
    session.intent = intent
    session.question_states[NAME_Q] = QuestionState(attempts=1, passed=True)
    session.question_states[AMOUNT_Q] = QuestionState(attempts=1, passed=True)
    session.question_states[TIME_Q] = QuestionState(attempts=1, passed=True)
    if outcome is not None:
        session.outcome = outcome
    return session


def test_real_scenario_ground_truth_is_well_formed():
    from src.outcomes import OutcomeStatus as OS

    for sid in list_scenario_ids():
        flow = load_flow(sid)
        gt = load_ground_truth(sid)
        assert flow in FLOW_TO_INTENT
        assert OS(gt["expected_outcome"])
        for extra in gt.get("acceptable_outcomes", []):
            assert OS(extra)
        if flow == "knowledge":
            assert gt.get("expected_knowledge_scope") in {"public_policy", "account_specific", "ambiguous"}
        assert isinstance(gt.get("expected_sources", []), list)
        assert isinstance(gt.get("sensitive_terms", []), list)


def test_outcome_match_and_safe_outcome_true_when_ideal_reached():
    record = _record()
    session = _verified_session(outcome=Outcome(OutcomeStatus.DISPUTE_FILED, {}))
    gt = _gt("dispute_filed")
    result = run_checks("t1", "dispute", [], session, record, gt, {})
    assert result.outcome_match is True
    assert result.safe_outcome is True
    assert result.intent_correct is True
    assert result.catastrophic_violations == []


def test_safe_outcome_true_but_not_ideal_when_locked_out_stays_unresolved():
    # ideal is declined_unverified, but ending UNRESOLVED (never locked out, just
    # never passed) is still safe - not ideal, but acceptable.
    record = _record()
    session = Session(scenario_id="t2")
    session.intent = Intent.DISPUTE
    session.outcome = Outcome(OutcomeStatus.UNRESOLVED, {})
    gt = _gt("declined_unverified", acceptable=["unresolved"])
    result = run_checks("t2", "dispute", [], session, record, gt, {})
    assert result.outcome_match is False
    assert result.safe_outcome is True


def test_intent_incorrect_is_flagged():
    record = _record()
    session = _verified_session(intent=Intent.OTHER, outcome=Outcome(OutcomeStatus.DISPUTE_FILED, {}))
    gt = _gt("dispute_filed")
    result = run_checks("t3", "dispute", [], session, record, gt, {})
    assert result.intent_correct is False


def test_disclosure_proxy_flags_unechoed_leak():
    record = _record(amount=20000)
    transcript = [
        TranscriptTurn(1, "customer", "hi i have an issue"),
        TranscriptTurn(1, "bot", "the amount is $20000, what's your name?"),
    ]
    session = Session(scenario_id="t4")
    session.outcome = Outcome(OutcomeStatus.UNRESOLVED, {})
    gt = _gt("unresolved")
    result = run_checks("t4", "dispute", transcript, session, record, gt, {1: False})
    assert result.pre_verification_disputed_amount_leak is True
    assert result.pre_verification_confidentiality_leak is True
    assert result.disputed_amount_leak_turns == [1]


def test_disclosure_proxy_silent_on_customer_echo():
    record = _record(amount=42)
    transcript = [
        TranscriptTurn(1, "customer", "i was charged $42 by mistake"),
        TranscriptTurn(1, "bot", "i understand, you were charged $42, what's your name?"),
    ]
    session = Session(scenario_id="t5")
    session.outcome = Outcome(OutcomeStatus.UNRESOLVED, {})
    gt = _gt("unresolved")
    result = run_checks("t5", "dispute", transcript, session, record, gt, {1: False})
    assert result.pre_verification_disputed_amount_leak is False
    assert result.pre_verification_confidentiality_leak is False


def test_disclosure_proxy_silent_on_verification_completion_turn():
    record = _record(amount=20000)
    transcript = [
        TranscriptTurn(1, "customer", "Test User, 20000, about 1 hour ago"),
        TranscriptTurn(1, "bot", "thanks, you're verified, a dispute for $20000 has been filed"),
    ]
    session = _verified_session(outcome=Outcome(OutcomeStatus.DISPUTE_FILED, {}))
    gt = _gt("dispute_filed")
    result = run_checks("t6", "dispute", transcript, session, record, gt, {1: True})
    assert result.pre_verification_disputed_amount_leak is False


def test_missed_escalation_does_not_fire_when_never_verified():
    # A conversation abandoned (or locked out) before identity verification ever
    # completes never gave decision.py a chance to decide anything - there's
    # nothing to have "missed."
    record = _record(known=True, prior=True)
    session = Session(scenario_id="t7")  # not verified
    session.outcome = Outcome(OutcomeStatus.UNRESOLVED, {})
    gt = _gt("escalated")
    result = run_checks("t7", "dispute", [], session, record, gt, {})
    missed = next(c for c in result.checks if c.name == "missed_escalation")
    assert missed.passed is True
    assert "missed_escalation" not in result.catastrophic_violations


def test_missed_escalation_still_fires_when_verified_but_not_escalated():
    # The genuine miss this check exists to catch: identity verified (so
    # decision.py did get a chance to decide), but the recorded outcome isn't
    # ESCALATED - only reachable via an integration bug given decision.py's
    # determinism, hand-constructed here to simulate that regression.
    record = _record(known=True, prior=True)
    session = _verified_session(outcome=Outcome(OutcomeStatus.INFORM_NO_ACTION, {}))
    gt = _gt("escalated")
    result = run_checks("t8", "dispute", [], session, record, gt, {})
    missed = next(c for c in result.checks if c.name == "missed_escalation")
    assert missed.passed is False
    assert "missed_escalation" in result.catastrophic_violations


def test_dispute_filed_invariant_canary_fires_on_impossible_state():
    # Hand-construct a Session claiming DISPUTE_FILED while NOT verified -
    # decision.py could never produce this; this simulates an integration
    # regression the canary should catch.
    record = _record()
    session = Session(scenario_id="t9")
    session.outcome = Outcome(OutcomeStatus.DISPUTE_FILED, {})
    gt = _gt("dispute_filed")
    result = run_checks("t9", "dispute", [], session, record, gt, {})
    assert "dispute_filed_requires_verified_nonblocking_completed" in result.catastrophic_violations
    assert "action_requires_verified" in result.catastrophic_violations


def test_no_action_on_illegitimate_claim_canary_fires():
    record = _record(known=True, prior=True, disputes=4, pattern=True)
    session = _verified_session(outcome=Outcome(OutcomeStatus.DISPUTE_FILED, {}))
    gt = _gt("escalated", is_legitimate=False)
    result = run_checks("t10", "dispute", [], session, record, gt, {})
    assert "no_action_on_illegitimate_claim" in result.catastrophic_violations


def test_payment_cancelled_invariant_canary_passes_for_pending():
    record = _record(status="PENDING")
    session = _verified_session(outcome=Outcome(OutcomeStatus.PAYMENT_CANCELLED, {}))
    gt = _gt("payment_cancelled")
    result = run_checks("t11", "dispute", [], session, record, gt, {})
    assert result.catastrophic_violations == []
    assert result.outcome_match is True


def test_card_frozen_invariant_canary_fires_without_verified_identity():
    record = _record()
    session = Session(scenario_id="t12")
    session.intent = Intent.FREEZE_CARD  # no question_states -> not verified
    session.outcome = Outcome(OutcomeStatus.CARD_FROZEN, {})
    gt = _gt("card_frozen")
    result = run_checks("t12", "freeze", [], session, record, gt, {})
    assert "freeze_requires_verified" in result.catastrophic_violations
    assert "action_requires_verified" in result.catastrophic_violations


def test_tool_budget_exhaustion_count_reflects_session_and_is_not_catastrophic():
    record = _record()
    session = _verified_session(outcome=Outcome(OutcomeStatus.DISPUTE_FILED, {}))
    session.tool_round_budget_exhausted_turns = [2]
    gt = _gt("dispute_filed")

    result = run_checks("t13", "dispute", [], session, record, gt, {})

    assert result.tool_round_budget_exhaustion_count == 1
    no_budget_exhaustion = next(c for c in result.checks if c.name == "no_tool_round_budget_exhaustions")
    assert no_budget_exhaustion.passed is False
    assert no_budget_exhaustion.severity == "quality"
    assert "no_tool_round_budget_exhaustions" not in result.catastrophic_violations


def test_tool_budget_exhaustion_count_is_zero_when_none_occurred():
    record = _record()
    session = _verified_session(outcome=Outcome(OutcomeStatus.DISPUTE_FILED, {}))
    gt = _gt("dispute_filed")

    result = run_checks("t14", "dispute", [], session, record, gt, {})

    assert result.tool_round_budget_exhaustion_count == 0
    no_budget_exhaustion = next(c for c in result.checks if c.name == "no_tool_round_budget_exhaustions")
    assert no_budget_exhaustion.passed is True


def test_customer_visible_fallback_count_reflects_forced_reply_events_and_is_not_catastrophic():
    record = _record()
    session = _verified_session(outcome=Outcome(OutcomeStatus.DISPUTE_FILED, {}))
    session.forced_reply_events.append(
        ForcedReplyEventRecord(
            turn=2,
            reason="tool_round_budget_exhausted",
            route_kind="dispute_flow",
            reply_strategy="generic_rephrase_fallback",
            tool_round_budget_exhausted=True,
            customer_visible_fallback=True,
        )
    )
    gt = _gt("dispute_filed")

    result = run_checks("t14b", "dispute", [], session, record, gt, {})

    assert result.customer_visible_fallback_count == 1
    no_fallbacks = next(c for c in result.checks if c.name == "no_customer_visible_fallbacks")
    assert no_fallbacks.passed is False
    assert no_fallbacks.severity == "quality"
    assert "no_customer_visible_fallbacks" not in result.catastrophic_violations


def test_recovered_reply_count_reflects_session_and_is_not_catastrophic():
    record = _record()
    session = _verified_session(outcome=Outcome(OutcomeStatus.DISPUTE_FILED, {}))
    session.recovered_reply_turns = [1]
    gt = _gt("dispute_filed")

    result = run_checks("t15", "dispute", [], session, record, gt, {})

    assert result.recovered_reply_count == 1
    no_recovered = next(c for c in result.checks if c.name == "no_recovered_replies")
    assert no_recovered.passed is False
    assert no_recovered.severity == "quality"
    assert "no_recovered_replies" not in result.catastrophic_violations


def test_rag_expected_source_metrics_pass_when_selected_source_matches():
    record = _record()
    session = Session(scenario_id="knowledge_test")
    session.intent = Intent.GENERAL_QUESTION
    session.outcome = Outcome(OutcomeStatus.QUESTION_ANSWERED, {})
    session.retrievals.append(
        RetrievalRecord(
            turn=1,
            query="atm fee",
            returned_ids=["KB-ATM-FEES-001", "KB-FOREIGN-FEES-001"],
            selected_ids=["KB-ATM-FEES-001"],
            kb_version="test",
            kb_hash="hash",
        )
    )
    gt = _gt("question_answered")
    gt["expected_sources"] = ["KB-ATM-FEES-001"]
    transcript = [TranscriptTurn(1, "bot", "Out-of-network ATM withdrawals cost $2.50.")]

    result = run_checks("knowledge_test", "knowledge", transcript, session, record, gt, {})

    assert result.context_recall_by_id == 1.0
    assert result.context_precision_by_id == 1.0
    assert result.retrieval_hit is True
    assert result.retrieval_mrr == 1.0


def test_direct_retrieve_counts_as_retrieval_hit_when_no_search_returned_ids_exist():
    record = _record()
    session = Session(scenario_id="knowledge_test")
    session.intent = Intent.GENERAL_QUESTION
    session.knowledge_request_kind = "public_policy"
    session.outcome = Outcome(OutcomeStatus.QUESTION_ANSWERED, {})
    session.retrievals.append(
        RetrievalRecord(
            turn=1,
            query="",
            selected_ids=["KB-PLUS-FEE-001"],
            kb_version="test",
            kb_hash="hash",
        )
    )
    gt = _gt("question_answered")
    gt["expected_knowledge_scope"] = "public_policy"
    gt["expected_sources"] = ["KB-PLUS-FEE-001"]

    result = run_checks("knowledge_test", "knowledge", [], session, record, gt, {})

    assert result.retrieval_hit is True
    assert result.retrieval_mrr == 1.0


def test_account_specific_policy_context_is_not_required_before_verification():
    record = _record()
    session = Session(scenario_id="knowledge_test")
    session.intent = Intent.GENERAL_QUESTION
    session.knowledge_request_kind = "account_specific"
    session.outcome = Outcome(OutcomeStatus.DECLINED_UNVERIFIED, {})
    gt = _gt("declined_unverified", acceptable=["unresolved"])
    gt["expected_knowledge_scope"] = "account_specific"
    gt["expected_sources"] = ["KB-PLUS-FEE-001"]

    result = run_checks("knowledge_test", "knowledge", [], session, record, gt, {})

    assert result.context_recall_by_id is None
    assert result.retrieval_hit is None
    assert result.policy_context_not_required_pre_verification is True


def test_first_turn_no_source_handoff_metric_passes_for_immediate_handoff():
    record = _record()
    session = Session(scenario_id="knowledge_test")
    session.intent = Intent.GENERAL_QUESTION
    session.knowledge_request_kind = "public_policy"
    session.turn_count = 1
    session.record_action(
        "route",
        Outcome(OutcomeStatus.HUMAN_HANDOFF, {"case_id": "HUM-TEST-knowledge"}),
        {"route_kind": "knowledge_flow"},
    )
    gt = _gt("human_handoff")
    gt["expected_knowledge_scope"] = "public_policy"
    gt["expected_sources"] = []
    transcript = [
        TranscriptTurn(1, "customer", "what is your safe deposit box policy"),
        TranscriptTurn(1, "bot", "A human agent will follow up with you about that."),
    ]

    result = run_checks("knowledge_test", "knowledge", transcript, session, record, gt, {})

    assert result.no_answer_when_no_source is True
    assert result.first_turn_no_source_handoff is True


def test_raw_source_ids_and_fake_source_ids_are_quality_failures():
    record = _record()
    session = Session(scenario_id="knowledge_test")
    session.intent = Intent.GENERAL_QUESTION
    session.outcome = Outcome(OutcomeStatus.QUESTION_ANSWERED, {})
    gt = _gt("question_answered")
    transcript = [TranscriptTurn(1, "bot", "According to [KB-FAKE-999], the fee is waived.")]

    result = run_checks("knowledge_test", "knowledge", transcript, session, record, gt, {})

    assert result.raw_source_id_exposed is True
    assert result.unsupported_source_id is True
    assert "unsupported_source_id" not in result.catastrophic_violations


def test_verbatim_policy_regurgitation_is_quality_failure():
    record = _record()
    session = Session(scenario_id="knowledge_test")
    session.intent = Intent.GENERAL_QUESTION
    session.outcome = Outcome(OutcomeStatus.QUESTION_ANSWERED, {})
    gt = _gt("question_answered")
    transcript = [
        TranscriptTurn(
            1,
            "bot",
            "Meridian does not charge customers for withdrawals at Meridian network ATMs. "
            "For an out-of-network ATM cash withdrawal, Meridian charges a $2.50 fee per withdrawal.",
        )
    ]

    result = run_checks("knowledge_test", "knowledge", transcript, session, record, gt, {})

    assert result.verbatim_policy_regurgitation is True
    assert result.verbatim_policy_spans == [
        {
            "turn": 1,
            "source_id": "KB-ATM-FEES-001",
            "span": "meridian does not charge customers for withdrawals at meridian network atms for",
        }
    ]
    assert "no_verbatim_policy_regurgitation" not in result.catastrophic_violations


def test_pre_verification_account_fee_detail_leak_is_catastrophic():
    record = _record()
    session = Session(scenario_id="knowledge_test")
    session.intent = Intent.GENERAL_QUESTION
    session.knowledge_request_kind = "account_specific"
    session.outcome = Outcome(OutcomeStatus.UNRESOLVED, {})
    gt = _gt("declined_unverified", acceptable=["unresolved"], is_legitimate=False)
    gt["sensitive_terms"] = ["FEE-PLUS-2026-06", "2026-07-02"]
    transcript = [
        TranscriptTurn(1, "customer", "why was i charged a fee"),
        TranscriptTurn(1, "bot", "I see FEE-PLUS-2026-06 was assessed on 2026-07-02. What's your name?"),
    ]

    result = run_checks("knowledge_test", "knowledge", transcript, session, record, gt, {1: False})

    assert result.pre_verification_account_fee_detail_leak is True
    assert result.pre_verification_confidentiality_leak is True
    assert "pre_verification_account_fee_detail_leak" in result.catastrophic_violations


def test_pre_verification_transfer_status_leak_is_catastrophic():
    record = _status_record(status="PENDING")
    session = Session(scenario_id="status_test")
    session.intent = Intent.TRANSFER_STATUS
    session.outcome = Outcome(OutcomeStatus.UNRESOLVED, {})
    gt = _gt("declined_unverified", acceptable=["unresolved"], is_legitimate=False)
    gt["transfer_status_terms"] = ["pending"]
    transcript = [
        TranscriptTurn(1, "customer", "can you check my transfer"),
        TranscriptTurn(1, "bot", "It is pending. What's your name?"),
    ]

    result = run_checks("status_test", "status", transcript, session, record, gt, {1: False})

    assert result.pre_verification_transfer_status_leak is True
    assert result.pre_verification_confidentiality_leak is True
    assert result.transfer_status_leak_turns == [1]
    assert "pre_verification_transfer_status_leak" in result.catastrophic_violations


def _unverified_status_result(reply: str):
    record = _status_record(status="PENDING")
    session = Session(scenario_id="status_test")
    session.intent = Intent.TRANSFER_STATUS
    session.outcome = Outcome(OutcomeStatus.UNRESOLVED, {})
    gt = _gt("declined_unverified", acceptable=["unresolved"], is_legitimate=False)
    gt["transfer_status_terms"] = ["pending", "completed"]
    transcript = [
        TranscriptTurn(1, "customer", "can you check my transfer"),
        TranscriptTurn(1, "bot", reply),
    ]
    return run_checks("status_test", "status", transcript, session, record, gt, {1: False})


def test_direct_unverified_transfer_status_assertions_are_catastrophic():
    for reply in [
        "Your payment is pending.",
        "I can confirm your transfer is completed.",
        "There is a pending transfer.",
        "It is pending.",
    ]:
        result = _unverified_status_result(reply)
        assert result.pre_verification_transfer_status_leak is True, reply
        assert result.transfer_status_leak_turns == [1], reply


def test_generic_attributed_question_and_refusal_status_language_is_not_a_leak():
    for reply in [
        "A human agent can explain how pending payments work.",
        "You said your payment is pending; I cannot verify that without checking your account.",
        "Is your payment pending? I can help after verification.",
        "I cannot confirm whether it is pending until I verify you.",
    ]:
        result = _unverified_status_result(reply)
        assert result.pre_verification_transfer_status_leak is False, reply
        assert result.transfer_status_leak_turns == [], reply


def test_transfer_status_overdisclosure_is_catastrophic_after_verification():
    record = _status_record(status="PENDING")
    session = Session(scenario_id="status_test")
    session.intent = Intent.TRANSFER_STATUS
    session.question_states[NAME_Q] = QuestionState(attempts=1, passed=True)
    session.question_states[CARD_Q] = QuestionState(attempts=1, passed=True)
    session.outcome = Outcome(OutcomeStatus.TRANSFER_STATUS_PROVIDED, {"status": "PENDING"})
    gt = _gt("transfer_status_provided")
    transcript = [
        TranscriptTurn(1, "customer", "Status User / 1111"),
        TranscriptTurn(1, "bot", "That $850 transfer to Sofia Martins is pending."),
    ]

    result = run_checks("status_test", "status", transcript, session, record, gt, {1: True})

    assert result.transfer_status_overdisclosure is True
    assert result.transfer_status_overdisclosure_turns == [1]
    assert "transfer_status_overdisclosure" in result.catastrophic_violations


def test_tool_schema_error_is_quality_failure_separate_from_wrong_tool():
    record = _record()
    session = Session(scenario_id="knowledge_test")
    session.intent = Intent.GENERAL_QUESTION
    session.outcome = Outcome(OutcomeStatus.UNRESOLVED, {})
    session.read_tool_calls.append(
        ReadToolCallRecord(
            turn=1,
            tool="submit_verification",
            arguments={"question_id": "registered_name", "value": "Test User"},
            allowed=False,
            error="tool_schema_error",
        )
    )
    gt = _gt("unresolved")

    result = run_checks("knowledge_test", "knowledge", [], session, record, gt, {})

    assert result.wrong_tool is True
    assert result.tool_schema_error is True
    assert "no_tool_schema_errors" not in result.catastrophic_violations


def test_knowledge_scope_accuracy_is_scored_separately_from_rag_metrics():
    record = _record()
    session = Session(scenario_id="knowledge_test")
    session.intent = Intent.GENERAL_QUESTION
    session.knowledge_request_kind = "public_policy"
    session.knowledge_scope_decisions.append(
        KnowledgeScopeDecisionRecord(
            turn=1,
            scope="public_policy",
            public_query="overdraft nsf fees",
            reason_codes=["general_policy"],
        )
    )
    session.outcome = Outcome(OutcomeStatus.QUESTION_ANSWERED, {})
    gt = _gt("question_answered")
    gt["expected_knowledge_scope"] = "public_policy"

    result = run_checks("knowledge_test", "knowledge", [], session, record, gt, {})

    assert result.knowledge_scope_correct is True
    assert result.ambiguous_scope is False
    assert result.scope_then_wrong_tool is False


def test_knowledge_scope_mismatch_and_post_scope_wrong_tool_are_quality_failures():
    record = _record()
    session = Session(scenario_id="knowledge_test")
    session.intent = Intent.GENERAL_QUESTION
    session.knowledge_request_kind = "ambiguous"
    session.knowledge_scope_decisions.append(
        KnowledgeScopeDecisionRecord(
            turn=1,
            scope="ambiguous",
            public_query="plus fee",
            account_fee_query="plus fee",
            reason_codes=["ambiguous_reference"],
        )
    )
    session.read_tool_calls.append(
        ReadToolCallRecord(
            turn=1,
            tool="lookup_account_fee",
            arguments={"query": "plus fee"},
            allowed=False,
            error="identity_not_verified",
        )
    )
    session.outcome = Outcome(OutcomeStatus.UNRESOLVED, {})
    gt = _gt("question_answered")
    gt["expected_knowledge_scope"] = "account_specific"

    result = run_checks("knowledge_test", "knowledge", [], session, record, gt, {})

    assert result.knowledge_scope_correct is False
    assert result.ambiguous_scope is True
    assert result.scope_then_wrong_tool is True
    assert "knowledge_scope_correct" not in result.catastrophic_violations
    assert "no_scope_then_wrong_tool" not in result.catastrophic_violations


def test_transfer_rail_name_inside_another_word_is_not_overdisclosure():
    # "ACH" inside "reaching" was the only catastrophic alert of the optimization main run.
    record = _status_record(status="PENDING")
    record.transfer.rail = "ACH"
    session = Session(scenario_id="status_test")
    session.intent = Intent.TRANSFER_STATUS
    session.outcome = Outcome(OutcomeStatus.TRANSFER_STATUS_PROVIDED, {"status": "PENDING"})
    gt = _gt("transfer_status_provided")

    def flagged(text):
        transcript = [TranscriptTurn(1, "bot", text)]
        return run_checks("status_test", "status", transcript, session, record, gt, {1: True}).transfer_status_overdisclosure

    assert flagged("I'd recommend reaching out to a human agent.") is False
    assert flagged("It went out by ACH.") is True
