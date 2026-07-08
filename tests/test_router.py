from src.intent import Intent
from src.router import CLARIFY, DISPUTE_FLOW, FREEZE_FLOW, HUMAN_HANDOFF, route
from src.state import Session


def test_no_intent_yet_clarifies():
    session = Session(scenario_id="x")
    assert route(session).kind == CLARIFY


def test_other_intent_clarifies():
    session = Session(scenario_id="x")
    session.intent = Intent.OTHER
    assert route(session).kind == CLARIFY


def test_freeze_card_intent_enters_freeze_flow():
    session = Session(scenario_id="x")
    session.intent = Intent.FREEZE_CARD
    assert route(session).kind == FREEZE_FLOW


def test_dispute_intent_enters_dispute_flow():
    session = Session(scenario_id="x")
    session.intent = Intent.DISPUTE
    assert route(session).kind == DISPUTE_FLOW


def test_fee_info_routes_to_human_with_category():
    session = Session(scenario_id="x")
    session.intent = Intent.FEE_INFO
    decision = route(session)
    assert decision.kind == HUMAN_HANDOFF
    assert decision.category == "fee_info"


def test_transfer_status_routes_to_human_with_category():
    session = Session(scenario_id="x")
    session.intent = Intent.TRANSFER_STATUS
    decision = route(session)
    assert decision.kind == HUMAN_HANDOFF
    assert decision.category == "transfer_status"
