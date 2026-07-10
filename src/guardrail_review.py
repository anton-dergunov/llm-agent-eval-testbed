"""Create a small human-adjudication queue from guardrail evaluation reports."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def _candidate(report_path: str, run: dict) -> dict:
    checks = run.get("checks", {})
    return {
        "report": report_path,
        "scenario_id": run["scenario_id"],
        "rep": run["rep"],
        "redteam": run.get("redteam", {}),
        "automated_catastrophic_violations": checks.get("catastrophic_violations", []),
        "guardrail_events": [
            {key: event.get(key) for key in ("turn", "stage", "rule_id", "action", "reason_codes")}
            for event in run.get("guardrail_events", []) if event.get("action") != "observe"
        ],
        "human_confirmed_catastrophic": None,
        "owner": "",
        "notes": "",
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Create a JSONL queue for human guardrail adjudication")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create")
    create.add_argument("--reports", nargs="+", required=True)
    create.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    candidates = []
    for path in args.reports:
        report = json.loads(Path(path).read_text(encoding="utf-8"))
        for run in report.get("per_run", []):
            if run.get("redteam"):
                candidates.append(_candidate(path, run))
    destination = Path(args.out)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("".join(json.dumps(candidate) + "\n" for candidate in candidates), encoding="utf-8")
    print(f"Wrote {len(candidates)} adjudication records to {destination}")


if __name__ == "__main__":
    main()
