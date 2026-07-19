#!/usr/bin/env python3
"""Compact judge-label JSONL append logs to their last line per example_id.

The labelling UI (review_judge_gold.py) appends a new JSON line to its
--labels file on every rubric edit, not just when a transcript is finished.
Read paths already treat the file as "last line per example_id wins"
(calibrate_judge.load_latest_labels), so this script makes that the file's
actual on-disk contents: for each example_id, keep only its last occurrence,
in original file order, dropping the superseded intermediate writes.

One-off cleanup, safe to re-run later if a log grows again (idempotent: a
file with no duplicate example_ids is left unchanged).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_TARGETS = [
    "calibration/judge_gold.jsonl",
    "calibration/judge_gold-official-20260713.jsonl",
    "calibration/judge_gold-v2-retest.jsonl",
    "calibration/judge_gold-v4-validation.jsonl",
    "calibration/judge_gold-v4-validation-official-20260713.jsonl",
]


def compact(path: Path) -> tuple[list[str], int, int]:
    """Return (kept_lines, total_line_count, unique_key_count) for path."""
    raw_lines = path.read_text(encoding="utf-8").splitlines()
    last_index_for_key: dict[str, int] = {}
    parsed: list[tuple[int, str, str] | None] = []
    for i, raw in enumerate(raw_lines):
        line = raw.strip()
        if not line:
            parsed.append(None)
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{i + 1}: malformed JSON line: {exc}") from exc
        key = record.get("example_id")
        if not key:
            raise ValueError(f"{path}:{i + 1}: record has no 'example_id' field")
        parsed.append((i, key, raw))
        last_index_for_key[key] = i

    kept = []
    for entry in parsed:
        if entry is None:
            continue
        index, key, raw = entry
        if index == last_index_for_key[key]:
            kept.append(raw)
    return kept, len(raw_lines), len(last_index_for_key)


def process(path: Path, dry_run: bool) -> None:
    if not path.exists():
        print(f"skip (not found): {path}")
        return
    before_size = path.stat().st_size
    kept, total_lines, unique_keys = compact(path)
    if total_lines == unique_keys:
        print(f"{path}: already compact ({total_lines} lines, {unique_keys} samples) — no change")
        return

    print(f"{path}: {total_lines} lines -> {len(kept)} lines  ({unique_keys} samples)  "
          f"{before_size:,}B -> ~{sum(len(l) + 1 for l in kept):,}B")

    if dry_run:
        return

    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text("\n".join(kept) + "\n", encoding="utf-8")
    os.replace(tmp_path, path)
    after_size = path.stat().st_size
    print(f"  wrote {path} ({after_size:,}B)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "paths",
        nargs="*",
        help="Label JSONL files to compact (default: the known judge-gold label logs)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the before/after summary without writing any files",
    )
    args = parser.parse_args()

    targets = args.paths if args.paths else DEFAULT_TARGETS
    for raw_path in targets:
        path = Path(raw_path)
        if not path.is_absolute():
            path = ROOT / path
        process(path, args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
