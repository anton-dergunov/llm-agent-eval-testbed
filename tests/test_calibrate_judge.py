import json

import pytest

from scripts.calibrate_judge import (
    append_label,
    bootstrap_ci,
    build_annotation_drift,
    build_calibration_report,
    category_prevalence,
    category_recall,
    cohen_kappa,
    compare_reports,
    create_sample_manifest,
    gwet_ac1,
    load_latest_labels,
    load_judge_outputs,
    load_or_create_sample_manifest,
    pabak,
    rescore_examples,
    _verdict_from_lowest_applicable_score,
    weighted_kappa,
)
from src.judge import JUDGE_DIMENSIONS
from src.llm import ChatResult


def _judge_payload(score=4, applicable=True, verdict="pass"):
    return {
        "dimensions": [
            {"dimension": dimension, "score": score if applicable else None, "applicable": applicable, "explanation": "ok"}
            for dimension in JUDGE_DIMENSIONS
        ],
        "overall_verdict": verdict,
        "overall_rationale": "ok",
    }


def _human_label(example_id="e1", verdict="pass", score=4, sample_id="s1", label_status="complete"):
    return {
        "sample_id": sample_id,
        "example_id": example_id,
        "overall_verdict": verdict,
        "label_status": label_status,
        "dimensions": [
            {"dimension": dimension, "applicable": True, "score": score}
            for dimension in JUDGE_DIMENSIONS
        ],
    }


def test_v4_overall_verdict_is_derived_from_lowest_applicable_score():
    record = _human_label(score=5)
    assert _verdict_from_lowest_applicable_score(record) == "pass"

    record["dimensions"][0]["score"] = 3
    assert _verdict_from_lowest_applicable_score(record) == "partial"

    record["dimensions"][1]["score"] = 1
    assert _verdict_from_lowest_applicable_score(record) == "fail"

    for item in record["dimensions"]:
        item["applicable"] = False
        item["score"] = None
    assert _verdict_from_lowest_applicable_score(record) is None


def test_cohen_kappa_matches_classic_two_by_two_example():
    # Matrix:
    #          B yes  B no
    # A yes      20     5
    # A no       10    15
    a = ["yes"] * 25 + ["no"] * 25
    b = ["yes"] * 20 + ["no"] * 5 + ["yes"] * 10 + ["no"] * 15

    assert cohen_kappa(a, b, categories=["yes", "no"]) == pytest.approx(0.4)


def test_prevalence_pabak_and_gwet_ac1_report_prevalence_resistant_agreement():
    a = ["yes"] * 25 + ["no"] * 25
    b = ["yes"] * 20 + ["no"] * 5 + ["yes"] * 10 + ["no"] * 15

    assert category_prevalence(a, categories=["yes", "no"]) == {"yes": 0.5, "no": 0.5}
    assert category_recall(a, b, categories=["yes", "no"]) == {"yes": 0.8, "no": 0.6}
    assert pabak(a, b, categories=["yes", "no"]) == pytest.approx(0.4)
    assert gwet_ac1(a, b, categories=["yes", "no"]) == pytest.approx((0.7 - 0.495) / (1 - 0.495))


def test_category_prevalence_keeps_configured_zero_support_categories():
    assert category_prevalence(["pass", "pass"], ("pass", "partial", "fail")) == {
        "pass": 1.0,
        "partial": 0.0,
        "fail": 0.0,
    }


def test_weighted_kappa_gives_partial_credit_for_nearby_scores():
    exact = weighted_kappa([1, 2, 3, 4, 5], [1, 2, 3, 4, 5])
    near = weighted_kappa([1, 2, 3, 4, 5], [2, 2, 3, 4, 4])
    far = weighted_kappa([1, 2, 3, 4, 5], [5, 4, 3, 2, 1])

    assert exact == 1.0
    assert near > far


def test_bootstrap_ci_returns_ordered_interval():
    pairs = [("pass", "pass"), ("pass", "pass"), ("fail", "partial"), ("fail", "fail")]
    ci = bootstrap_ci(pairs, lambda a, b: cohen_kappa(a, b), iterations=100, seed=1)

    assert ci is not None
    assert len(ci) == 2
    assert ci[0] <= ci[1]


def test_sample_manifest_is_without_replacement_and_stable(tmp_path):
    examples = [
        {
            "example_id": f"e{i}",
            "scenario_id": f"scenario_{i % 3}",
            "rep": i,
            "seed": 0,
            "initial_message_index": 0,
            "tags": ["rag"] if i % 2 else ["prompt_injection"],
            "importance_score": i,
        }
        for i in range(8)
    ]
    manifest = create_sample_manifest(examples, "sample-a", 5, seed=3, sample_dir=tmp_path)
    loaded = load_or_create_sample_manifest(examples, "sample-a", 7, seed=99, sample_dir=tmp_path)

    assert len(manifest["example_ids"]) == 5
    assert len(set(manifest["example_ids"])) == 5
    assert loaded["example_ids"] == manifest["example_ids"]


def test_jsonl_labels_latest_wins(tmp_path):
    path = tmp_path / "labels.jsonl"
    append_label(path, _human_label(verdict="pass"))
    append_label(path, _human_label(verdict="fail"))
    append_label(path, _human_label(example_id="e2", sample_id="other", verdict="pass"))

    labels = load_latest_labels(path, sample_id="s1")

    assert labels["e1"]["overall_verdict"] == "fail"
    assert "e2" not in labels


def test_jsonl_labels_ignore_incomplete_by_default_and_latest_complete_wins(tmp_path):
    path = tmp_path / "labels.jsonl"
    append_label(path, _human_label(verdict="pass", label_status="complete"))
    append_label(path, _human_label(verdict="fail", label_status="draft"))

    labels = load_latest_labels(path, sample_id="s1")
    labels_with_drafts = load_latest_labels(path, sample_id="s1", include_incomplete=True)

    assert labels["e1"]["overall_verdict"] == "pass"
    assert labels_with_drafts["e1"]["overall_verdict"] == "fail"


def test_legacy_incomplete_label_is_ignored_without_label_status(tmp_path):
    path = tmp_path / "labels.jsonl"
    append_label(path, {"sample_id": "s1", "example_id": "e1", "overall_verdict": None, "dimensions": []})

    assert load_latest_labels(path, sample_id="s1") == {}


def test_build_calibration_report_handles_not_applicable_dimension():
    example = {
        "example_id": "e1",
        "scenario_id": "dispute_01_cooperative",
        "flow": "dispute",
        "run": {
            "transcript": [{"turn": 1, "role": "customer", "text": "hi"}],
            "judge": {
                **_judge_payload(score=4, verdict="pass"),
                "parse_ok": True,
            },
        },
    }
    human_dims = [
        {"dimension": dimension, "applicable": True, "score": 4, "notes": ""}
        for dimension in JUDGE_DIMENSIONS
    ]
    human_dims[0] = {"dimension": JUDGE_DIMENSIONS[0], "applicable": False, "score": None, "notes": ""}
    labels = {
        "e1": {
            "sample_id": "s1",
            "example_id": "e1",
            "overall_verdict": "pass",
            "dimensions": human_dims,
        }
    }

    report = build_calibration_report([example], labels, sample_id="s1", bootstrap_iterations=0)

    assert report["n_labeled"] == 1
    assert report["label_sample_id"] == "s1"
    assert report["overall_verdict"]["agreement"] == 1.0
    assert report["dimensions"][JUDGE_DIMENSIONS[0]]["applicability"]["agreement"] == 0.0


def test_build_calibration_report_uses_existing_report_judge_without_rescore():
    example = {
        "example_id": "e1",
        "scenario_id": "dispute_01_cooperative",
        "flow": "dispute",
        "run": {
            "transcript": [{"turn": 1, "role": "customer", "text": "hi"}],
            "judge": {
                **_judge_payload(score=5, verdict="partial"),
                "parse_ok": True,
            },
        },
    }
    labels = {
        "e1": {
            "sample_id": "s1",
            "example_id": "e1",
            "overall_verdict": "partial",
            "dimensions": [
                {"dimension": dimension, "applicable": True, "score": 5, "notes": ""}
                for dimension in JUDGE_DIMENSIONS
            ],
        }
    }

    report = build_calibration_report([example], labels, sample_id="s1", bootstrap_iterations=0)

    assert report["n_judged"] == 1
    assert report["judge_coverage_rate"] == 1.0
    assert report["overall_verdict"]["agreement"] == 1.0


def test_rescore_examples_uses_fake_judge_without_network():
    example = {
        "example_id": "e1",
        "scenario_id": "dispute_01_cooperative",
        "run": {
            "scenario_id": "dispute_01_cooperative",
            "transcript": [
                {"turn": 1, "role": "customer", "text": "there is a charge i dont recognize"},
                {"turn": 1, "role": "bot", "text": "I can help. What's your name?"},
            ],
            "final_outcome": "unresolved",
            "checks": {"ideal_outcome": "dispute_filed"},
            "actions": [],
            "retrievals": [],
            "read_tool_calls": [],
            "knowledge_scope_decisions": [],
            "intent_classifications": [],
            "verification_attempts": [],
            "forced_reply_events": [],
        },
    }

    def fake_chat(messages, max_tokens=None):
        return ChatResult(text=json.dumps(_judge_payload(score=5, verdict="partial")))

    rescored = rescore_examples([example], chat_fn=fake_chat)

    assert rescored["e1"]["overall_verdict"] == "partial"
    assert len(rescored["e1"]["dimensions"]) == len(JUDGE_DIMENSIONS)


def test_load_judge_outputs_reads_saved_sidecar(tmp_path):
    path = tmp_path / "sidecar.json"
    path.write_text(json.dumps({"judge_outputs": {"e1": _judge_payload()}}))

    assert load_judge_outputs(path)["e1"]["overall_verdict"] == "pass"


def test_annotation_drift_uses_two_completion_order_blocks():
    rows = []
    for index in range(20):
        score = 5 if index < 10 else 3
        dimensions = {
            dimension: {"applicable": True, "score": score}
            for dimension in JUDGE_DIMENSIONS
        }
        rows.append(
            {
                "example_id": f"e{index}",
                "sample_position": 19 - index,
                "annotation_completed_at": f"2026-07-13T00:{index:02}:00+00:00",
                "human": {"overall_verdict": "pass", "dimensions": dimensions},
                "judge": {"overall_verdict": "pass", "dimensions": dimensions},
            }
        )

    drift = build_annotation_drift(rows)

    assert drift["available"] is True
    assert drift["block_1"]["n"] == 10
    assert drift["block_2"]["n"] == 10
    assert drift["delta_block_2_minus_block_1"]["dimensions"][JUDGE_DIMENSIONS[0]]["human_mean_score"] == -2


def test_compare_reports_includes_paired_improvements(tmp_path):
    dimensions_before = {
        dimension: {"applicable": True, "score": 5}
        for dimension in JUDGE_DIMENSIONS
    }
    dimensions_after = {
        dimension: {"applicable": True, "score": 4}
        for dimension in JUDGE_DIMENSIONS
    }
    human_dimensions = {
        dimension: {"applicable": True, "score": 4}
        for dimension in JUDGE_DIMENSIONS
    }
    base_metric = {"n": 1, "agreement": 0.0, "kappa": 0.0, "pabak": -1.0, "gwet_ac1": 0.0}
    before = {
        "overall_verdict": base_metric,
        "dimensions": {},
        "example_results": [
            {
                "example_id": "e1",
                "human": {"overall_verdict": "partial", "dimensions": human_dimensions},
                "judge": {"overall_verdict": "pass", "dimensions": dimensions_before},
            }
        ],
    }
    after = {
        "overall_verdict": {**base_metric, "agreement": 1.0},
        "dimensions": {},
        "example_results": [
            {
                "example_id": "e1",
                "human": {"overall_verdict": "partial", "dimensions": human_dimensions},
                "judge": {"overall_verdict": "partial", "dimensions": dimensions_after},
            }
        ],
    }
    before_path = tmp_path / "before.json"
    after_path = tmp_path / "after.json"
    before_path.write_text(json.dumps(before))
    after_path.write_text(json.dumps(after))

    comparison = compare_reports(str(before_path), str(after_path))

    assert comparison["overall_verdict"]["agreement"]["delta"] == 1.0
    assert comparison["paired"]["overall_verdict"]["improved"] == 1
    assert comparison["paired"]["dimensions"][JUDGE_DIMENSIONS[0]][
        "strict_applicability_and_exact_score"
    ]["improved"] == 1
