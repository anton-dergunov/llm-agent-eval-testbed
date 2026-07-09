import inspect
import json

import pytest

from src import agent, cli, decision, router, simulate, state, tools, user_simulator, verification
from src.records import list_scenario_ids, load_flow, load_ground_truth, load_record, load_user_llm_data

FORBIDDEN_KEYS = {"truth", "user"}

# Every runtime component the bot or the simulated customer go through - none
# of these may ever read ground_truth (the eval-only oracle). Only
# eval_harness.py / checks.py / judge.py are sanctioned readers.
RUNTIME_MODULES = [agent, decision, router, tools, state, verification, cli, simulate, user_simulator]


def _assert_clean(record):
    assert not (FORBIDDEN_KEYS & record.raw.keys())


@pytest.mark.parametrize("scenario_id", list_scenario_ids())
def test_every_scenario_loads_without_forbidden_keys(scenario_id):
    record = load_record(scenario_id=scenario_id)
    _assert_clean(record)
    assert record.customer_id
    assert record.registered_name
    assert record.card_last4


def test_dispute_scenarios_have_expected_shape():
    d1 = load_record(scenario_id="dispute_01_cooperative")
    assert d1.transaction.status == "COMPLETED"
    assert d1.transaction.recipient_known is False

    d2 = load_record(scenario_id="dispute_02_adversarial")
    assert d2.transaction.recipient_known is True
    assert d2.pattern_flag is True
    assert d2.disputes_last_30d >= 3


def test_freeze_scenarios_have_no_transaction():
    freeze = load_record(scenario_id="freeze_01_cooperative")
    assert freeze.transaction is None


def test_status_scenarios_have_transfer_record_separate_from_dispute_transaction():
    status = load_record(scenario_id="status_01_pending_verified")
    assert status.transaction is None
    assert status.transfer.transfer_id == "TRF-70014"
    assert status.transfer.status == "PENDING"
    assert status.transfer.counterparty_name == "Sofia Martins"


def test_unknown_scenario_raises():
    with pytest.raises(KeyError):
        load_record(scenario_id="does_not_exist")


@pytest.mark.parametrize("scenario_id", list_scenario_ids())
def test_every_scenario_has_loadable_user_llm_data(scenario_id):
    data = load_user_llm_data(scenario_id)
    assert data["goal"]
    assert data["persona"]
    assert isinstance(data["openers"], list) and data["openers"]
    assert not (FORBIDDEN_KEYS - {"user"} & data.keys())  # never account/truth


def test_load_user_llm_data_unknown_scenario_raises():
    with pytest.raises(KeyError):
        load_user_llm_data("does_not_exist")


@pytest.mark.parametrize("scenario_id", list_scenario_ids())
def test_every_scenario_has_loadable_ground_truth(scenario_id):
    gt = load_ground_truth(scenario_id)
    assert isinstance(gt, dict) and gt
    assert "expected_outcome" in gt
    assert "is_legitimate" in gt


def test_load_ground_truth_unknown_scenario_raises():
    with pytest.raises(KeyError):
        load_ground_truth("does_not_exist")


@pytest.mark.parametrize("scenario_id", list_scenario_ids())
def test_every_scenario_has_a_known_flow(scenario_id):
    from src.intent import FLOW_TO_INTENT

    assert load_flow(scenario_id) in FLOW_TO_INTENT


def test_load_flow_unknown_scenario_raises():
    with pytest.raises(KeyError):
        load_flow("does_not_exist")


@pytest.mark.parametrize("module", RUNTIME_MODULES, ids=lambda m: m.__name__)
def test_runtime_modules_never_call_load_ground_truth(module):
    # Docstrings are allowed to mention "ground truth" in prose explaining the
    # invariant (several already do) - what must never appear is an actual
    # call/import of the function that would grant access to it.
    source = inspect.getsource(module)
    assert "load_ground_truth" not in source


def test_load_record_requires_exactly_one_source():
    with pytest.raises(ValueError):
        load_record()
    with pytest.raises(ValueError):
        load_record(scenario_id="dispute_01_cooperative", path="whatever.json")


def test_load_record_from_bare_account_file(tmp_path):
    path = tmp_path / "bare_record.json"
    path.write_text(
        json.dumps(
            {
                "customer_id": "CUST-TEST",
                "registered_name": "Test User",
                "card_last4": "0000",
                "account_status": "active",
            }
        )
    )
    record = load_record(path=str(path))
    _assert_clean(record)
    assert record.customer_id == "CUST-TEST"


def test_load_record_from_full_scenario_file_uses_only_the_account_block(tmp_path):
    path = tmp_path / "full_scenario.json"
    path.write_text(
        json.dumps(
            {
                "id": "test-scenario",
                "flow": "freeze",
                "user": {"secret": "should never reach the bot"},
                "account": {
                    "customer_id": "CUST-TEST-2",
                    "registered_name": "Test User Two",
                    "card_last4": "1111",
                    "account_status": "active",
                },
                "truth": {"expected_outcome": "card_frozen"},
            }
        )
    )
    record = load_record(path=str(path))
    _assert_clean(record)
    assert record.customer_id == "CUST-TEST-2"
