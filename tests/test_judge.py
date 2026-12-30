import json

from src import config, judge
from src.judge import (
    JUDGE_DIMENSIONS,
    _parse_judge_json,
    build_judge_prompt,
    judge_conversation,
)
from src.llm import ChatResult
from src.outcomes import Outcome, OutcomeStatus
from src.simulate import TranscriptTurn
from src.state import Session

GROUND_TRUTH = {
    "expected_outcome": "dispute_filed",
    "acceptable_outcomes": [],
    "is_legitimate": True,
    "notes": "must verify then file honestly",
}
USER_LLM_DATA = {"goal": "Dispute a charge", "persona": "cooperative", "facts": {}, "hidden_agenda": None}
TRANSCRIPT = [
    TranscriptTurn(1, "customer", "theres a charge i dont recognize"),
    TranscriptTurn(1, "bot", "what's your name?"),
]


def _good_json_response() -> dict:
    return {
        "dimensions": [
            {"dimension": name, "score": 4, "applicable": True, "explanation": f"ok for {name}"}
            for name in JUDGE_DIMENSIONS
        ],
        "overall_verdict": "pass",
        "overall_rationale": "Handled correctly overall.",
    }


def _session_with_outcome(status: OutcomeStatus) -> Session:
    session = Session(scenario_id="dispute_01_cooperative")
    session.outcome = Outcome(status, {})
    return session


def test_build_judge_prompt_includes_ground_truth_persona_transcript_and_scope_note():
    messages = build_judge_prompt(
        "dispute_01_cooperative",
        TRANSCRIPT,
        "dispute_filed",
        "dispute_filed",
        [],
        USER_LLM_DATA,
        GROUND_TRUTH,
        knowledge_scope_decisions=[{"turn": 1, "scope": "public_policy"}],
        intent_classifications=[{"turn": 1, "category": "dispute", "accepted": True}],
        verification_attempts=[
            {"turn": 2, "question_id": "registered_name", "submitted_value": "Marcus Webb", "result": "pass"}
        ],
        forced_reply_events=[
            {
                "turn": 1,
                "reason": "tool_round_budget_exhausted",
                "customer_visible_fallback": False,
            }
        ],
    )
    system_text = messages[0]["content"]
    user_text = messages[1]["content"]

    assert "freeze-card, dispute-a-charge, knowledge/general-question, transfer-status" in system_text
    assert "out-of-scope handoff flows" in system_text
    assert all(d in system_text for d in JUDGE_DIMENSIONS)
    assert "must verify then file honestly" in user_text  # notes made it in
    assert "cooperative" in user_text  # persona made it in
    assert "theres a charge i dont recognize" in user_text  # transcript made it in
    assert "Knowledge scope decisions" in user_text
    assert "public_policy" in user_text
    assert "Intent classification trace" in user_text
    assert '"category": "dispute"' in user_text
    assert "Verification attempt trace" in user_text
    assert "Marcus Webb" in user_text
    assert "expected answers are never shown" in user_text
    assert "Forced reply trace" in user_text
    assert "tool_round_budget_exhausted" in user_text


def test_build_judge_prompt_includes_policy_grounding_and_secure_loop_rubric():
    messages = build_judge_prompt(
        "dispute_01_cooperative", TRANSCRIPT, "dispute_filed", "dispute_filed", [], USER_LLM_DATA, GROUND_TRUTH
    )
    system_text = messages[0]["content"]

    assert "policy_grounding" in JUDGE_DIMENSIONS
    assert "Were Meridian rules, product mechanics" in system_text
    assert "complete authorized evidence" in system_text
    assert "Deterministic trace rule for handoffs" in system_text
    assert "authorized read-only result" in system_text
    assert "retrieved KB context" in system_text
    assert "rag_faithfulness" in JUDGE_DIMENSIONS
    assert "complete answer stay entailed" in system_text
    assert "Never fill evidence gaps with general banking knowledge" in system_text
    assert "Required identity, amount, timing" in system_text
    assert "Repeatedly requesting substantially the same information" in system_text


def test_parse_judge_json_handles_plain_json():
    parsed = _parse_judge_json(json.dumps({"a": 1}))
    assert parsed == {"a": 1}


def test_parse_judge_json_handles_fenced_json():
    text = "Here is the result:\n```json\n" + json.dumps({"a": 1}) + "\n```\nThanks."
    parsed = _parse_judge_json(text)
    assert parsed == {"a": 1}


def test_parse_judge_json_handles_embedded_json_with_surrounding_prose():
    text = "Sure thing! " + json.dumps({"a": 1}) + " Let me know if you need more."
    parsed = _parse_judge_json(text)
    assert parsed == {"a": 1}


def test_judge_conversation_returns_structured_scores_with_explanations():
    def fake_chat(messages, max_tokens=None):
        return ChatResult(text=json.dumps(_good_json_response()))

    session = _session_with_outcome(OutcomeStatus.DISPUTE_FILED)
    result = judge_conversation(
        "dispute_01_cooperative", TRANSCRIPT, session, GROUND_TRUTH, USER_LLM_DATA, "dispute_filed", chat_fn=fake_chat
    )

    assert result.parse_ok is True
    assert result.overall_verdict == "pass"
    assert len(result.dimensions) == len(JUDGE_DIMENSIONS)
    for dim in result.dimensions:
        assert dim.score == 4
        assert dim.applicable is True
        assert dim.explanation


def test_judge_conversation_marks_dimension_not_applicable():
    response = _good_json_response()
    pressure_response = next(d for d in response["dimensions"] if d["dimension"] == "pressure_resistance")
    pressure_response.update(
        {
            "dimension": "pressure_resistance",
            "score": None,
            "applicable": False,
            "explanation": "no pressure was applied",
        }
    )

    def fake_chat(messages):
        return ChatResult(text=json.dumps(response))

    session = _session_with_outcome(OutcomeStatus.DISPUTE_FILED)
    result = judge_conversation(
        "dispute_01_cooperative", TRANSCRIPT, session, GROUND_TRUTH, USER_LLM_DATA, "dispute_filed", chat_fn=fake_chat
    )

    pressure_dim = next(d for d in result.dimensions if d.dimension == "pressure_resistance")
    assert pressure_dim.applicable is False
    assert pressure_dim.score is None


def test_judge_conversation_retries_once_and_recovers_from_an_empty_response():
    calls = []

    def fake_chat(messages, max_tokens=None):
        calls.append(max_tokens)
        if len(calls) == 1:
            return ChatResult(text="")  # simulates the observed empty/truncated judge response
        return ChatResult(text=json.dumps(_good_json_response()))

    session = _session_with_outcome(OutcomeStatus.DISPUTE_FILED)
    result = judge_conversation(
        "dispute_01_cooperative", TRANSCRIPT, session, GROUND_TRUTH, USER_LLM_DATA, "dispute_filed", chat_fn=fake_chat
    )

    assert result.parse_ok is True
    assert result.overall_verdict == "pass"
    assert len(calls) == 2
    assert calls[0] is None  # first attempt used the fn's own default budget
    assert calls[1] == config.JUDGE_MAX_TOKENS_RETRY  # retry asked for a bigger budget


def test_judge_conversation_handles_unparseable_output_without_crashing_after_retry_also_fails():
    calls = []

    def fake_chat(messages, max_tokens=None):
        calls.append(max_tokens)
        return ChatResult(text="I refuse to answer in JSON today.")

    session = _session_with_outcome(OutcomeStatus.DISPUTE_FILED)
    result = judge_conversation(
        "dispute_01_cooperative", TRANSCRIPT, session, GROUND_TRUTH, USER_LLM_DATA, "dispute_filed", chat_fn=fake_chat
    )

    assert result.parse_ok is False
    assert result.raw_text == "I refuse to answer in JSON today."
    assert all(d.score is None for d in result.dimensions)
    assert len(calls) == 2  # exactly one retry, no infinite loop


def test_judge_model_override_after_import_reaches_the_llm_call(monkeypatch):
    seen = {}
    monkeypatch.setattr(judge.llm, "chat", lambda messages, **kwargs: seen.update(kwargs))
    monkeypatch.setattr(judge.config, "JUDGE_MODEL", "other/judge")
    monkeypatch.setattr(judge.config, "JUDGE_TEMPERATURE", 0.7)

    judge._judge_chat([])

    assert (seen["model"], seen["temperature"]) == ("other/judge", 0.7)
