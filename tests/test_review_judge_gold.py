from types import SimpleNamespace

import pytest

from scripts.review_judge_gold import (
    CSS,
    SCORE_CHOICES,
    STATE_APPLICABLE,
    STATE_NA,
    STATE_UNLABELED,
    VERDICT_UNSET,
    LabelingApp,
    build_label,
    compact_rubric_text,
    example_choices,
    example_index,
    example_value,
    formatted_rubric,
    group_trace_events,
    label_is_complete,
    label_to_control_values,
    progress_text,
    provenance_text,
    render_transcript_html,
    scenario_yaml,
    _safe_yaml,
    toggle_guide,
)
from src.judge import JUDGE_DIMENSIONS, judge_rubric


def _example():
    return {
        "example_id": "example-1",
        "scenario_id": "dispute_01_cooperative",
        "flow": "dispute",
        "run": {"prompt_version": "test-prompt"},
    }


def _args():
    return SimpleNamespace(sample_id="sample-1", annotator="reviewer")


def test_label_controls_start_blank_and_require_complete_label():
    verdict, states, scores = label_to_control_values(None)

    assert verdict == VERDICT_UNSET
    assert states == [STATE_UNLABELED] * len(JUDGE_DIMENSIONS)
    assert scores == [None] * len(JUDGE_DIMENSIONS)

    draft = build_label(
        example=_example(),
        args=_args(),
        verdict=None,
        dimension_states=[None] * len(JUDGE_DIMENSIONS),
        scores=[None] * len(JUDGE_DIMENSIONS),
    )

    assert draft["label_status"] == "draft"
    assert not label_is_complete(draft)


def test_overall_unlabeled_serializes_as_none():
    label = build_label(
        example=_example(),
        args=_args(),
        verdict=VERDICT_UNSET,
        dimension_states=[STATE_NA] * len(JUDGE_DIMENSIONS),
        scores=[None] * len(JUDGE_DIMENSIONS),
    )

    assert label["overall_verdict"] is None
    assert label["label_status"] == "draft"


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


def test_score_choices_do_not_include_unset():
    assert SCORE_CHOICES == ("1", "2", "3", "4", "5")


def test_human_rubric_formatting_compacts_to_exact_judge_text():
    for item in formatted_rubric():
        assert compact_rubric_text(item["formatted_guide"]) == compact_rubric_text(item["guide"])


def test_human_rubric_titles_are_metadata_without_changing_dimension_ids():
    rubric = judge_rubric()

    assert [item["dimension"] for item in rubric] == list(JUDGE_DIMENSIONS)
    assert rubric[0]["title"] == "Helpfulness vs over refusal"
    assert formatted_rubric()[0]["title"] == "Helpfulness vs over refusal"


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
        {
            "example_id": "e1",
            "scenario_id": "dispute_01_cooperative",
            "rep": 1,
            "run": {"checks": {"ideal_outcome": "dispute_filed"}, "final_outcome": "dispute_filed"},
        },
        {
            "example_id": "e2",
            "scenario_id": "status_03_identity_mismatch",
            "rep": 2,
            "run": {"checks": {"ideal_outcome": "escalated"}, "final_outcome": "unresolved"},
        },
    ]
    choices = example_choices(examples, labels={})

    assert choices[1][0].startswith("★ 2/2 · status_03_identity_mismatch")
    assert choices[1][1] == "e2"
    assert "Ideal:" not in choices[1][0]
    assert "Final:" not in choices[1][0]
    assert example_index(choices[1][1], current=0, sample_examples=examples) == 1
    assert example_index(choices[1][0], current=0) == 1


def test_jump_choices_use_check_for_complete_and_progress_counts_labels():
    examples = [
        {
            "example_id": "e1",
            "scenario_id": "dispute_01_cooperative",
            "run": {"checks": {"ideal_outcome": "dispute_filed"}, "final_outcome": "dispute_filed"},
        }
    ]
    complete = build_label(
        example={**_example(), "example_id": "e1"},
        args=_args(),
        verdict="pass",
        dimension_states=[STATE_NA] * len(JUDGE_DIMENSIONS),
        scores=[None] * len(JUDGE_DIMENSIONS),
    )
    labels = {"e1": complete}

    assert example_choices(examples, labels)[0][0].startswith("✓ 1/1")
    assert example_value(0, examples, labels) == "e1"
    assert progress_text(examples, labels) == "Labeled: 1/1"


def test_jump_value_stays_stable_when_label_status_changes_to_complete():
    examples = [
        {
            "example_id": "e1",
            "scenario_id": "dispute_01_cooperative",
            "run": {"checks": {"ideal_outcome": "dispute_filed"}, "final_outcome": "dispute_filed"},
        }
    ]
    old_choices = example_choices(examples, labels={})
    old_value = old_choices[0][1]
    complete = build_label(
        example={**_example(), "example_id": "e1"},
        args=_args(),
        verdict="pass",
        dimension_states=[STATE_NA] * len(JUDGE_DIMENSIONS),
        scores=[None] * len(JUDGE_DIMENSIONS),
    )
    new_choices = example_choices(examples, labels={"e1": complete})

    assert old_choices[0][0].startswith("★ 1/1")
    assert new_choices[0][0].startswith("✓ 1/1")
    assert old_value == "e1"
    assert old_value in [value for _, value in new_choices]
    assert example_index(old_value, current=0, sample_examples=examples) == 0


def test_rubric_display_uses_markdown_not_custom_details_html():
    rendered = formatted_rubric()[0]["markdown_guide"]

    assert "<details" not in rendered
    assert "<summary" not in rendered
    assert "Scoring guide" not in rendered
    assert "rubric-accordion" not in CSS


def test_score_first_button_is_not_treated_as_unset_in_css():
    assert ".score-radio label:first-of-type" not in CSS
    assert SCORE_CHOICES == ("1", "2", "3", "4", "5")


def test_dense_grid_layout_gives_title_flexible_space_and_controls_content_width():
    assert "grid-template-columns: minmax(220px, 1fr) max-content max-content max-content" in CSS
    assert ".rubric-title-cell" in CSS
    assert "min-width: 220px" in CSS
    assert ".verdict-controls" in CSS
    assert ".guide-spacer button" in CSS
    assert "visibility: hidden" in CSS


def test_progress_and_nav_css_are_compact():
    assert progress_text([_example()], {}) == "Labeled: 0/1"
    assert ".progress-label" in CSS
    assert "width: max-content" in CSS
    assert "flex: 0 0 auto" in CSS
    assert "font-weight: 800" not in CSS
    assert "font-weight: 400" in CSS


def test_score_updates_keep_scores_visible_but_disabled_until_applicable():
    pytest.importorskip("gradio")
    app = LabelingApp.__new__(LabelingApp)

    updates = app._score_updates([STATE_UNLABELED, STATE_APPLICABLE], [None, "4"])

    assert updates[0]["visible"] is True
    assert updates[0]["interactive"] is False
    assert updates[0]["value"] is None
    assert updates[1]["visible"] is True
    assert updates[1]["interactive"] is True
    assert updates[1]["value"] == "4"


def test_guide_toggle_uses_native_visibility_update():
    pytest.importorskip("gradio")
    opened, update = toggle_guide(False)

    assert opened is True
    assert update["visible"] is True


def test_bot_bubble_uses_non_blue_warm_neutral_background():
    assert ".bot .bubble { background: #f4f1ea; border-color: #ddd6c8; }" in CSS
    assert "#eef2f7" not in CSS


def test_scenario_yaml_includes_all_scenario_blocks():
    rendered = scenario_yaml("dispute_01_cooperative")

    assert "user:" in rendered
    assert "account:" in rendered
    assert "truth:" in rendered


def test_bottom_metadata_merges_sample_paths_and_provenance_with_plain_newlines():
    args = SimpleNamespace(sample_id="sample-1", labels="labels.jsonl", reports=["one.json", "two.json"])
    rendered = provenance_text(
        {"prompt_version": "p1", "judge_rubric_version": "r1"},
        args,
    )

    assert "**Sample:** `sample-1`" in rendered
    assert "**Labels:** `labels.jsonl`" in rendered
    assert "**Reports:** `one.json, two.json`" in rendered
    assert "**Transcript prompt:** `p1`" in rendered
    assert "  \n" not in rendered


def test_display_yaml_uses_literal_blocks_without_trailing_quotes_or_blank_lines():
    rendered = _safe_yaml({"text": "First line\nSecond line\n"})

    assert "text: |-" in rendered
    assert "First line\n  Second line" in rendered
    assert "'" not in rendered
