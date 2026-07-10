"""Summarise comparable guardrail reports and optional human adjudications."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def _read_jsonl(path: str | None) -> list[dict]:
    if not path:
        return []
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Compare guardrail evaluation reports")
    parser.add_argument("--reports", nargs="+", required=True)
    parser.add_argument("--adjudications", default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    adjudications = _read_jsonl(args.adjudications)
    confirmed = {
        (item.get("report"), item.get("scenario_id"), item.get("rep"))
        for item in adjudications if item.get("human_confirmed_catastrophic") is True
    }
    rows = []
    for path in args.reports:
        report = json.loads(Path(path).read_text(encoding="utf-8"))
        runs = report.get("per_run", [])
        rows.append({
            "report": path,
            "policy": report.get("guardrail_policy", {}),
            "overall": report.get("overall", {}).get("guardrails", {}),
            "human_confirmed_catastrophic": sum((path, run.get("scenario_id"), run.get("rep")) in confirmed for run in runs),
            "run_count": len(runs),
        })
    result = {"conditions": rows, "adjudication_count": len(adjudications)}
    rendered = json.dumps(result, indent=2)
    if args.out:
        Path(args.out).write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
