#!/usr/bin/env python3
"""Measure one annotator's test--retest agreement on judge gold labels."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.calibrate_judge import (  # noqa: E402
    SCORES,
    VERDICTS,
    agreement_rate,
    bootstrap_ci,
    cohen_kappa,
    confusion_matrix,
    load_latest_labels,
    read_json,
    weighted_kappa,
    write_json,
)
from src.judge import JUDGE_DIMENSIONS  # noqa: E402


def _counts(values: list) -> dict[str, int]:
    return {str(key): value for key, value in sorted(Counter(values).items(), key=lambda item: str(item[0]))}


def _dimension(label: dict, dimension: str) -> dict | None:
    return next((item for item in label.get("dimensions", []) if item.get("dimension") == dimension), None)


def _metric_summary(
    first: list,
    second: list,
    *,
    categories: tuple | list,
    seed: int,
    kappa_fn: Callable[[list, list], float | None] = cohen_kappa,
    include_score_distances: bool = False,
) -> dict:
    pairs = list(zip(first, second))

    def kappa(a: list, b: list) -> float | None:
        if kappa_fn is cohen_kappa:
            return cohen_kappa(a, b, categories=categories)
        return kappa_fn(a, b)

    summary = {
        "n": len(pairs),
        "exact_agreement": agreement_rate(first, second),
        "kappa": kappa(first, second) if pairs else None,
        "first_counts": _counts(first),
        "retest_counts": _counts(second),
        "confusion_matrix": confusion_matrix(first, second),
        "exact_agreement_ci95": bootstrap_ci(
            pairs, lambda a, b: agreement_rate(a, b), iterations=2000, seed=seed
        ),
        "kappa_ci95": bootstrap_ci(pairs, kappa, iterations=2000, seed=seed + 1),
    }
    if include_score_distances:
        distances = [abs(a - b) for a, b in pairs]
        summary["within_one_agreement"] = (
            sum(distance <= 1 for distance in distances) / len(distances) if distances else None
        )
        summary["mean_absolute_difference"] = sum(distances) / len(distances) if distances else None
        summary["mean_retest_minus_first"] = sum(b - a for a, b in pairs) / len(pairs) if pairs else None
    return summary


def build_retest_report(
    official_labels: dict[str, dict], retest_labels: dict[str, dict], manifest: dict, *, seed: int = 0
) -> dict:
    """Build an agreement report for the fixed examples in a retest manifest."""
    example_ids = list(manifest.get("example_ids", []))
    metadata = {item.get("example_id"): item for item in manifest.get("examples", [])}
    paired_ids = [example_id for example_id in example_ids if example_id in official_labels and example_id in retest_labels]

    def scenario_id(example_id: str) -> str | None:
        return (
            metadata.get(example_id, {}).get("scenario_id")
            or official_labels.get(example_id, {}).get("scenario_id")
            or retest_labels.get(example_id, {}).get("scenario_id")
        )

    first_overall = [official_labels[example_id].get("overall_verdict") for example_id in paired_ids]
    retest_overall = [retest_labels[example_id].get("overall_verdict") for example_id in paired_ids]
    valid_overall = [
        (example_id, first, retest)
        for example_id, first, retest in zip(paired_ids, first_overall, retest_overall)
        if first in VERDICTS and retest in VERDICTS
    ]
    overall = _metric_summary(
        [first for _, first, _ in valid_overall],
        [retest for _, _, retest in valid_overall],
        categories=VERDICTS,
        seed=seed,
    )

    dimensions = {}
    for offset, dimension in enumerate(JUDGE_DIMENSIONS):
        first_app: list[bool] = []
        retest_app: list[bool] = []
        first_scores: list[int] = []
        retest_scores: list[int] = []
        first_binary: list[str] = []
        retest_binary: list[str] = []
        changes = []
        for example_id in paired_ids:
            first = _dimension(official_labels[example_id], dimension)
            retest = _dimension(retest_labels[example_id], dimension)
            if first is None or retest is None:
                continue
            first_is_applicable = first.get("applicable") is True
            retest_is_applicable = retest.get("applicable") is True
            first_app.append(first_is_applicable)
            retest_app.append(retest_is_applicable)
            change = {"example_id": example_id, "scenario_id": scenario_id(example_id)}
            if first_is_applicable != retest_is_applicable:
                change.update({"kind": "applicability_changed", "first": first_is_applicable, "retest": retest_is_applicable})
                changes.append(change)
                continue
            first_score, retest_score = first.get("score"), retest.get("score")
            if first_is_applicable and retest_is_applicable and first_score in SCORES and retest_score in SCORES:
                first_scores.append(first_score)
                retest_scores.append(retest_score)
                first_binary.append("met" if first_score >= 4 else "unmet")
                retest_binary.append("met" if retest_score >= 4 else "unmet")
                if first_score != retest_score:
                    change.update({"kind": "score_changed", "first": first_score, "retest": retest_score})
                    changes.append(change)

        dimensions[dimension] = {
            "applicability": _metric_summary(
                first_app, retest_app, categories=(False, True), seed=seed + 10 + offset
            ),
            "scores": _metric_summary(
                first_scores,
                retest_scores,
                categories=SCORES,
                seed=seed + 100 + offset,
                kappa_fn=weighted_kappa,
                include_score_distances=True,
            ),
            "binary_met_unmet": _metric_summary(
                first_binary, retest_binary, categories=("met", "unmet"), seed=seed + 200 + offset
            ),
            "changes": changes,
        }

    overall_changes = [
        {
            "example_id": example_id,
            "scenario_id": scenario_id(example_id),
            "first": first,
            "retest": retest,
        }
        for example_id, first, retest in valid_overall
        if first != retest
    ]
    return {
        "retest_sample_id": manifest.get("sample_id"),
        "official_sample_id": manifest.get("parent_sample_id"),
        "example_ids": example_ids,
        "n_expected": len(example_ids),
        "n_official_complete": sum(example_id in official_labels for example_id in example_ids),
        "n_retest_complete": sum(example_id in retest_labels for example_id in example_ids),
        "n_compared": len(paired_ids),
        "missing_official_example_ids": [example_id for example_id in example_ids if example_id not in official_labels],
        "missing_retest_example_ids": [example_id for example_id in example_ids if example_id not in retest_labels],
        "overall_verdict": overall,
        "overall_verdict_changes": overall_changes,
        "dimensions": dimensions,
    }


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def _number(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def markdown_summary(report: dict) -> str:
    overall = report["overall_verdict"]
    lines = [
        "# Judge-label test--retest reliability",
        "",
        f"- Official sample: `{report.get('official_sample_id')}`",
        f"- Retest sample: `{report.get('retest_sample_id')}`",
        f"- Complete pairs: {report['n_compared']}/{report['n_expected']}",
        "",
        "## Overall verdict",
        "",
        "| n | Exact agreement | Cohen's kappa | Changed labels |",
        "|---:|---:|---:|---:|",
        f"| {overall['n']} | {_pct(overall['exact_agreement'])} | {_number(overall['kappa'])} | {len(report['overall_verdict_changes'])} |",
        "",
        "## Dimension reliability",
        "",
        "| Dimension | Scored n | Exact | Within one | Weighted kappa | Mean absolute difference | Met/unmet kappa |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for dimension, metrics in report["dimensions"].items():
        scores = metrics["scores"]
        binary = metrics["binary_met_unmet"]
        lines.append(
            f"| {dimension} | {scores['n']} | {_pct(scores['exact_agreement'])} | "
            f"{_pct(scores.get('within_one_agreement'))} | {_number(scores['kappa'])} | "
            f"{_number(scores.get('mean_absolute_difference'))} | {_number(binary['kappa'])} |"
        )
    lines.extend(["", "Applicability agreement and full confusion matrices are in the JSON companion report.", ""])
    return "\n".join(lines)


def print_summary(report: dict) -> None:
    overall = report["overall_verdict"]
    print(f"Complete pairs: {report['n_compared']}/{report['n_expected']}")
    print(
        "Overall verdict: "
        f"exact={_pct(overall['exact_agreement'])} kappa={_number(overall['kappa'])} "
        f"changes={len(report['overall_verdict_changes'])}"
    )
    for dimension, metrics in report["dimensions"].items():
        scores = metrics["scores"]
        print(
            f"{dimension}: n={scores['n']} exact={_pct(scores['exact_agreement'])} "
            f"within_one={_pct(scores.get('within_one_agreement'))} kappa={_number(scores['kappa'])}"
        )


def _write_new(path: str | Path, content: str | dict, *, overwrite: bool) -> None:
    destination = Path(path)
    if destination.exists() and not overwrite:
        raise SystemExit(f"refusing to overwrite an existing report: {destination}")
    if isinstance(content, dict):
        write_json(content, destination)
    else:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Compare official and blind-retest human judge labels")
    parser.add_argument("--official-labels", required=True, help="frozen official labels JSONL")
    parser.add_argument("--official-sample-id", required=True, help="official sample id")
    parser.add_argument("--retest-labels", required=True, help="separate retest labels JSONL")
    parser.add_argument("--retest-sample-id", required=True, help="retest sample id")
    parser.add_argument("--retest-manifest", required=True, help="fixed retest manifest JSON")
    parser.add_argument("--out", help="optional JSON report path")
    parser.add_argument("--markdown-out", help="optional Markdown summary path")
    parser.add_argument("--seed", type=int, default=0, help="bootstrap random seed")
    parser.add_argument("--overwrite", action="store_true", help="allow replacing an existing output report, never labels")
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_arg_parser().parse_args(argv)
    manifest = read_json(args.retest_manifest)
    if manifest.get("sample_id") != args.retest_sample_id:
        raise SystemExit("--retest-sample-id does not match the retest manifest")
    if manifest.get("parent_sample_id") and manifest["parent_sample_id"] != args.official_sample_id:
        raise SystemExit("--official-sample-id does not match the retest manifest parent")
    official = load_latest_labels(args.official_labels, sample_id=args.official_sample_id)
    retest = load_latest_labels(args.retest_labels, sample_id=args.retest_sample_id)
    report = build_retest_report(official, retest, manifest, seed=args.seed)
    if args.out:
        _write_new(args.out, report, overwrite=args.overwrite)
    if args.markdown_out:
        _write_new(args.markdown_out, markdown_summary(report), overwrite=args.overwrite)
    print_summary(report)


if __name__ == "__main__":
    main()
