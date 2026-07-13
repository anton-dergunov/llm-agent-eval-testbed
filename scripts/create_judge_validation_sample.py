#!/usr/bin/env python3
"""Freeze a blind judge-validation sample from unused saved conversations."""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.calibrate_judge import (  # noqa: E402
    DEFAULT_SAMPLE_DIR,
    load_report_examples,
    read_json,
    sample_manifest_path,
    write_json,
)
from src.judge import judge_rubric_provenance  # noqa: E402


def _flow_quotas(examples: list[dict], sample_size: int) -> dict[str, int]:
    counts = Counter(example["flow"] for example in examples)
    total = sum(counts.values())
    raw = {flow: sample_size * count / total for flow, count in counts.items()}
    quotas = {flow: min(counts[flow], int(raw[flow])) for flow in counts}
    remaining = sample_size - sum(quotas.values())
    for flow in sorted(counts, key=lambda name: (-(raw[name] - int(raw[name])), name)):
        if remaining <= 0:
            break
        if quotas[flow] < counts[flow]:
            quotas[flow] += 1
            remaining -= 1
    if remaining:
        raise ValueError("could not allocate requested sample across flows")
    return dict(sorted(quotas.items()))


def select_validation_examples(examples: list[dict], sample_size: int, seed: int) -> tuple[list[dict], dict[str, int]]:
    """Select proportionally by flow, covering scenarios before adding repeats."""
    if not 0 < sample_size <= len(examples):
        raise ValueError(f"sample size must be between 1 and {len(examples)}")
    rng = random.Random(seed)
    quotas = _flow_quotas(examples, sample_size)
    selected: list[dict] = []

    by_flow: dict[str, list[dict]] = defaultdict(list)
    for example in examples:
        by_flow[example["flow"]].append(example)

    for flow in sorted(by_flow):
        quota = quotas[flow]
        candidates = sorted(by_flow[flow], key=lambda item: item["example_id"])
        by_scenario: dict[str, list[dict]] = defaultdict(list)
        for example in candidates:
            by_scenario[example["scenario_id"]].append(example)

        scenario_names = sorted(by_scenario)
        rng.shuffle(scenario_names)
        chosen: list[dict] = []
        for scenario_id in scenario_names[:quota]:
            scenario_candidates = sorted(by_scenario[scenario_id], key=lambda item: item["example_id"])
            chosen.append(rng.choice(scenario_candidates))

        chosen_ids = {item["example_id"] for item in chosen}
        remainder = [item for item in candidates if item["example_id"] not in chosen_ids]
        rng.shuffle(remainder)
        chosen.extend(remainder[: quota - len(chosen)])
        selected.extend(chosen)

    rng.shuffle(selected)
    return selected, quotas


def build_manifest(
    examples: list[dict],
    selected: list[dict],
    sample_id: str,
    seed: int,
    reports: list[str],
    exclusions: list[tuple[str, set[str]]],
    quotas: dict[str, int],
) -> dict:
    selected_ids = [example["example_id"] for example in selected]
    source_started_at = sorted({example.get("report_started_at") for example in examples})
    return {
        "sample_id": sample_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "purpose": "fresh_blind_semantic_rubric_validation",
        "sample_size_requested": len(selected),
        "sample_size": len(selected),
        "seed": seed,
        "strategy": "fixed_seed_flow_proportional_with_scenario_coverage_v1",
        "labeling_rubric": judge_rubric_provenance(),
        "source": {
            "reports": reports,
            "report_started_at": source_started_at,
            "candidate_count": len(examples) + len(set().union(*(ids for _, ids in exclusions))),
            "eligible_unused_count": len(examples),
            "reserved_after_selection": len(examples) - len(selected),
            "exclusions": [{"manifest": path, "count": len(ids)} for path, ids in exclusions],
            "generalization_note": (
                "These are unseen saved conversations from the same candidate report and scenario families. "
                "They test trace-level validation, not new-scenario or new-model generalization."
            ),
        },
        "coverage": {
            "eligible_flows": dict(sorted(Counter(example["flow"] for example in examples).items())),
            "selected_flow_quotas": quotas,
            "selected_scenarios": dict(sorted(Counter(example["scenario_id"] for example in selected).items())),
        },
        "example_ids": selected_ids,
        "examples": [
            {
                "example_id": example["example_id"],
                "scenario_id": example["scenario_id"],
                "flow": example["flow"],
                "rep": example["rep"],
                "seed": example["seed"],
                "initial_message_index": example["initial_message_index"],
                "tags": example["tags"],
            }
            for example in selected
        ],
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports", nargs="+", required=True, help="saved candidate report JSON path(s)")
    parser.add_argument("--sample-id", required=True, help="new stable sample manifest id")
    parser.add_argument("--sample-size", type=int, default=30)
    parser.add_argument("--seed", type=int, default=20260714)
    parser.add_argument("--sample-dir", default=str(DEFAULT_SAMPLE_DIR))
    parser.add_argument(
        "--exclude-manifest",
        action="append",
        default=[],
        help="existing sample manifest whose example ids must be excluded; repeat as needed",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_arg_parser().parse_args(argv)
    out = sample_manifest_path(args.sample_id, args.sample_dir)
    if out.exists():
        raise SystemExit(f"refusing to overwrite frozen manifest: {out}")

    all_examples = load_report_examples(args.reports)
    by_id = {example["example_id"]: example for example in all_examples}
    if len(by_id) != len(all_examples):
        raise SystemExit("candidate reports contain duplicate example ids")

    exclusions: list[tuple[str, set[str]]] = []
    excluded_ids: set[str] = set()
    for path in args.exclude_manifest:
        ids = set(read_json(path).get("example_ids", []))
        exclusions.append((path, ids))
        excluded_ids.update(ids)

    eligible = [example for example in all_examples if example["example_id"] not in excluded_ids]
    selected, quotas = select_validation_examples(eligible, args.sample_size, args.seed)
    manifest = build_manifest(eligible, selected, args.sample_id, args.seed, args.reports, exclusions, quotas)
    write_json(manifest, out)

    print(f"wrote {out}")
    print(f"selected {len(selected)}/{len(eligible)} unused examples; reserved {len(eligible) - len(selected)}")
    print("flow quotas: " + json.dumps(quotas, sort_keys=True))


if __name__ == "__main__":
    main()
