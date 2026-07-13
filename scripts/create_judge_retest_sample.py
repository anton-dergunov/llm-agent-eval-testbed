#!/usr/bin/env python3
"""Create a small, blind test--retest manifest from a frozen gold sample.

This script intentionally never reads or writes a human-label JSONL file.  Its
only output is a new manifest, which can then be opened in review_judge_gold.py
with a new, empty labels path.
"""

from __future__ import annotations

import argparse
import json
import sys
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


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_example_ids(path: str | Path) -> list[str]:
    """Read one whitespace-separated example id per line (blank lines allowed)."""
    return [item for item in Path(path).read_text(encoding="utf-8").split() if item]


def build_retest_manifest(source_manifest: dict, example_ids: list[str], retest_sample_id: str) -> dict:
    """Return a manifest preserving the requested retest order and source metadata."""
    if not example_ids:
        raise ValueError("at least one example id is required")
    if len(set(example_ids)) != len(example_ids):
        duplicates = sorted({item for item in example_ids if example_ids.count(item) > 1})
        raise ValueError(f"example ids must be unique; duplicates: {', '.join(duplicates)}")

    source_by_id = {item["example_id"]: item for item in source_manifest.get("examples", [])}
    source_ids = set(source_manifest.get("example_ids", []))
    missing = [item for item in example_ids if item not in source_ids]
    if missing:
        raise ValueError(
            "every retest id must belong to the frozen source manifest; unknown: " + ", ".join(missing)
        )

    return {
        "sample_id": retest_sample_id,
        "created_at": utc_now(),
        "sample_size_requested": len(example_ids),
        "sample_size": len(example_ids),
        "strategy": "fixed_test_retest_v1",
        "parent_sample_id": source_manifest.get("sample_id"),
        "parent_manifest_created_at": source_manifest.get("created_at"),
        "labeling_rubric": source_manifest.get("labeling_rubric"),
        "example_ids": example_ids,
        "examples": [source_by_id.get(example_id, {"example_id": example_id}) for example_id in example_ids],
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Create a blind judge-label test--retest manifest")
    parser.add_argument(
        "--source-manifest",
        required=True,
        help="frozen official sample manifest (for example calibration/samples/judge-gold-v2.json)",
    )
    parser.add_argument("--retest-sample-id", required=True, help="new sample id; must differ from the source")
    parser.add_argument("--sample-dir", default=str(DEFAULT_SAMPLE_DIR), help="directory for the new manifest")
    ids = parser.add_mutually_exclusive_group(required=True)
    ids.add_argument("--ids-file", help="text file containing the fixed example ids, one per line")
    ids.add_argument("--example-id", action="append", help="fixed example id; repeat this option for each id")
    parser.add_argument(
        "--reports",
        nargs="+",
        help="optional eval report JSON path(s); validates that every retest example can be displayed",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_arg_parser().parse_args(argv)
    source_path = Path(args.source_manifest)
    source = read_json(source_path)
    if args.retest_sample_id == source.get("sample_id"):
        raise SystemExit("--retest-sample-id must differ from the source sample id")
    example_ids = read_example_ids(args.ids_file) if args.ids_file else list(args.example_id or [])

    try:
        manifest = build_retest_manifest(source, example_ids, args.retest_sample_id)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    if args.reports:
        available = {example["example_id"] for example in load_report_examples(args.reports)}
        unavailable = [example_id for example_id in example_ids if example_id not in available]
        if unavailable:
            raise SystemExit(
                "the supplied report(s) cannot display these example ids: " + ", ".join(unavailable)
            )

    destination = sample_manifest_path(args.retest_sample_id, args.sample_dir)
    if destination.exists():
        raise SystemExit(f"refusing to overwrite an existing manifest: {destination}")
    write_json(manifest, destination)
    print(f"Created blind retest manifest: {destination}")
    print(f"Source sample: {source.get('sample_id')}  Retest examples: {len(example_ids)}")
    print("No label file was read or written.")


if __name__ == "__main__":
    main()
