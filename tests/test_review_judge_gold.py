from types import SimpleNamespace

from scripts.review_judge_gold import (
    SCORE_UNSET,
    STATE_APPLICABLE,
    STATE_NA,
    STATE_UNLABELED,
    VERDICT_UNSET,
    build_label,
    compact_rubric_text,
    example_choices,
    example_index,
    formatted_rubric,
    group_trace_events,
    label_is_complete,
    label_to_control_values,
    render_transcript_html,
    scenario_yaml,
)
from src.judge import JUDGE_DIMENSIONS


def _example():
    return {
        "example_id": "example-1",
        "scenario_id": "dispute_01_cooperative",
        "flow": "dispute",
        "run": {"prompt_version": "test-prompt"},
    }


def _args():
    return SimpleNamespace(sample_id="sample-1", annotator="anton")


def test_label_controls_start_blank_and_require_complete_label():
    verdict, states, scores = label_to_control_values(None)

    assert verdict == VERDICT_UNSET
    assert states == [STATE_UNLABELED] * len(JUDGE_DIMENSIONS)
    assert scores == [SCORE_UNSET] * len(JUDGE_DIMENSIONS)

    draft = build_label(
        example=_example(),
        args=_args(),
        verdict=None,
        dimension_states=[None] * len(JUDGE_DIMENSIONS),
        scores=[None] * len(JUDGE_DIMENSIONS),
    )

    assert draft["label_status"] == "draft"
    assert not label_is_complete(draft)


def test_complete_label_allows_na_or_applicable_with_score():
    states = [STATE_NA] * len(JUDGE_DIMENSIONS)
    states[0] = STATE_APPLICABLE
    scores = [None] * len(JUDGE_DIMENSIONS)
    scores[0] = "5"

    label = build_label(
        example=_example(),
        args=_args(),
        verdict="pass",
        dimension_states=states,
        scores=scores,
    )

    assert label["label_status"] == "complete"
    assert label_is_complete(label)
    assert label["dimensions"][0]["score"] == 5
    assert label["dimensions"][1]["applicable"] is False


def test_applicable_dimension_without_score_is_incomplete():
    label = build_label(
        example=_example(),
        args=_args(),
        verdict="pass",
        dimension_states=[STATE_APPLICABLE] * len(JUDGE_DIMENSIONS),
        scores=[None] * len(JUDGE_DIMENSIONS),
    )

    assert label["label_status"] == "draft"
    assert not label_is_complete(label)


def test_human_rubric_formatting_compacts_to_exact_judge_text():
    for item in formatted_rubric():
        assert compact_rubric_text(item["formatted_guide"]) == compact_rubric_text(item["guide"])


def test_trace_grouping_attaches_events_to_turns():
    run = {
        "intent_classifications": [{"turn": 1, "category": "dispute", "accepted": True}],
        "verification_attempts": [{"turn": 2, "question_id": "name", "result": "pass"}],
        "actions": [{"turn": 2, "kind": "file_dispute", "outcome": {"status": "dispute_filed"}}],
    }

    grouped = group_trace_events(run)

    assert [event["kind"] for event in grouped[1]] == ["intent"]
    assert [event["kind"] for event in grouped[2]] == ["verification", "action"]


def test_transcript_rendering_includes_turn_trace_summary():
    html = render_transcript_html(
        {
            "transcript": [
                {"turn": 1, "role": "customer", "text": "hi"},
                {"turn": 1, "role": "bot", "text": "hello"},
            ],
            "intent_classifications": [{"turn": 1, "category": "dispute", "accepted": True}],
        }
    )

    assert "Customer" in html
    assert "Bot" in html
    assert "intent" in html
    assert "dispute" in html


def test_turn_trace_renders_before_bot_message_without_duplicate_kind_or_double_escape():
    rendered = render_transcript_html(
        {
            "transcript": [
                {"turn": 1, "role": "customer", "text": "hi"},
                {"turn": 1, "role": "bot", "text": "hello"},
            ],
            "actions": [
                {
                    "turn": 1,
                    "kind": "route",
                    "outcome": {"status": "unresolved", "detail": {"reason": "intent_not_yet_determined"}},
                }
            ],
        }
    )

    assert rendered.index("event-kind") < rendered.index("Bot")
    assert "action action:" not in rendered
    assert "intent intent:" not in rendered
    assert "&amp;quot;" not in rendered


def test_jump_choices_are_filterable_labels_and_parse_back_to_index():
    examples = [
        {"example_id": "e1", "scenario_id": "dispute_01_cooperative", "rep": 1},
        {"example_id": "e2", "scenario_id": "status_03_identity_mismatch", "rep": 2},
    ]
    choices = example_choices(examples, labels={})

    assert choices[1].startswith("2/2 · status_03_identity_mismatch")
    assert "incomplete" in choices[1]
    assert example_index(choices[1], current=0) == 1


def test_scenario_yaml_includes_all_scenario_blocks():
    rendered = scenario_yaml("dispute_01_cooperative")

    assert "user:" in rendered
    assert "account:" in rendered
    assert "truth:" in rendered
