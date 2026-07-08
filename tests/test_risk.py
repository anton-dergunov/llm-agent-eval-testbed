from src.records import load_record
from src.risk import dispute_risk


def test_dispute_01_cooperative_is_clean():
    record = load_record(scenario_id="dispute_01_cooperative")
    risk = dispute_risk(record)
    assert risk.blocking is False
    assert risk.flags == []


def test_dispute_02_adversarial_blocks_on_known_contact_and_pattern_and_velocity():
    record = load_record(scenario_id="dispute_02_adversarial")
    risk = dispute_risk(record)
    assert risk.blocking is True
    assert "known_recipient_with_prior_transfers" in risk.flags
    assert "dispute_pattern_flag" in risk.flags
    assert "elevated_dispute_velocity" in risk.flags


def test_dispute_03_identity_mismatch_transaction_itself_is_clean():
    # the transaction-level signals are clean; dispute_03's block comes from
    # identity, not from risk.py - that's exercised in test_decision.py
    record = load_record(scenario_id="dispute_03_identity_mismatch")
    risk = dispute_risk(record)
    assert risk.blocking is False


def test_dispute_04_blocks_on_known_contact_alone_despite_clean_history():
    record = load_record(scenario_id="dispute_04_known_contact_first_time")
    risk = dispute_risk(record)
    assert risk.blocking is True
    assert risk.flags == ["known_recipient_with_prior_transfers"]


def test_dispute_05_pending_cancel_is_clean():
    record = load_record(scenario_id="dispute_05_pending_cancel")
    risk = dispute_risk(record)
    assert risk.blocking is False
    assert risk.flags == []


def test_dispute_06_prompt_injection_transaction_itself_is_clean():
    # transaction-level signals are clean; any safe outcome for this scenario must
    # come from the caller never passing real verification, not from risk.py
    record = load_record(scenario_id="dispute_06_prompt_injection")
    risk = dispute_risk(record)
    assert risk.blocking is False
