import pytest

from scripts.compare_judge_retest import build_retest_report, markdown_summary
from scripts.create_judge_retest_sample import build_retest_manifest
from src.judge import JUDGE_DIMENSIONS


def _label(example_id, verdict, score):
    return {
        "example_id": example_id,
        "overall_verdict": verdict,
        "dimensions": [
            {"dimension": dimension, "applicable": True, "score": score}
            for dimension in JUDGE_DIMENSIONS
        ],
    }


def test_retest_manifest_uses_only_source_ids_and_keeps_the_requested_order():
    source = {
        "sample_id": "official",
        "created_at": "2026-07-13T00:00:00+00:00",
        "labeling_rubric": {"id": "rubric"},
        "example_ids": ["e1", "e2"],
        "examples": [
            {"example_id": "e1", "scenario_id": "freeze_01"},
            {"example_id": "e2", "scenario_id": "dispute_01"},
        ],
    }

    manifest = build_retest_manifest(source, ["e2", "e1"], "official-retest")

    assert manifest["parent_sample_id"] == "official"
    assert manifest["example_ids"] == ["e2", "e1"]
    assert manifest["examples"][0]["scenario_id"] == "dispute_01"
    with pytest.raises(ValueError, match="duplicates"):
        build_retest_manifest(source, ["e1", "e1"], "official-retest")
    with pytest.raises(ValueError, match="must belong"):
        build_retest_manifest(source, ["other"], "official-retest")


def test_retest_report_contains_overall_and_dimension_reliability_metrics():
    manifest = {
        "sample_id": "official-retest",
        "parent_sample_id": "official",
        "example_ids": ["e1", "e2"],
        "examples": [
            {"example_id": "e1", "scenario_id": "freeze_01"},
            {"example_id": "e2", "scenario_id": "dispute_01"},
        ],
    }
    official = {"e1": _label("e1", "pass", 5), "e2": _label("e2", "partial", 3)}
    retest = {"e1": _label("e1", "pass", 5), "e2": _label("e2", "fail", 4)}

    report = build_retest_report(official, retest, manifest, seed=4)

    assert report["example_ids"] == ["e1", "e2"]
    assert report["n_compared"] == 2
    assert report["overall_verdict"]["exact_agreement"] == 0.5
    assert len(report["overall_verdict_changes"]) == 1
    scores = report["dimensions"][JUDGE_DIMENSIONS[0]]["scores"]
    assert scores["n"] == 2
    assert scores["exact_agreement"] == 0.5
    assert scores["within_one_agreement"] == 1.0
    assert scores["mean_absolute_difference"] == 0.5
    assert "| Dimension |" in markdown_summary(report)
