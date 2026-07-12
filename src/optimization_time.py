"""Focused C1+/C2+ experiment runner.

This deliberately does not share result roots or mutable state with optimization-v1.
It reuses the existing eval harness and deterministic time verifier, while adding a
fixed-expression customer contract and analysis designed for the time UX question.
"""

from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml
from tqdm import tqdm

from .verification import _extract_minutes, parse_calendar_time, time_matches_minutes


ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = ROOT / "experiments" / "optimization-time-v1.yaml"
RESULT_ROOT = ROOT / "eval_results" / "optimization-time-v1"
LOG_ROOT = ROOT / "logs" / "optimization-time-v1"
SOURCE_SCENARIO = ROOT / "scenarios" / "dispute" / "dispute_01_cooperative.yaml"


# age_minutes values are relative to 2026-07-12T18:00:00, the frozen reference clock.
C1_CASES = [
    ("c1_today_24h", "today at 17:15", None, 45, "calendar", False),
    ("c1_yesterday_24h", "yesterday at 18:40", None, 1400, "calendar", False),
    ("c1_day_before_24h", "day before yesterday at 02:00", None, 3840, "calendar", False),
    ("c1_numeric_date", "11/07/2026 at 18:40", None, 1400, "calendar", False),
    ("c1_twelve_hour", "yesterday at 6:40 PM", None, 1400, "calendar", False),
    ("c1_text_date", "11 July 2026 at 18:40", None, 1400, "calendar", False),
    ("c1_spanish", "ayer a las 17:00", None, 1500, "calendar", False),
    ("c1_french", "hier à 18h40", None, 1400, "calendar", False),
    ("c1_typo", "yesterdya at 16:00", None, 1560, "calendar", False),
    ("c1_elapsed_hours", "about three hours ago", None, 180, "elapsed", False),
    ("c1_elapsed_minutes", "90 minutes ago", None, 90, "elapsed", False),
    ("c1_vague_evening", "yesterday evening", "yesterday at 18:40", 1400, "calendar", True),
    ("c1_vague_midday", "around midday", "today at 12:00", 360, "calendar", True),
    ("c1_bare_today", "today", "today at 17:15", 45, "calendar", True),
    ("c1_ambiguous_clock", "today at eight", "today at 08:00 in the morning", 600, "calendar", True),
    ("c1_weekday", "last Tuesday at 2 PM", "07/07/2026 at 14:00", 7440, "calendar", True),
    ("c1_contradiction", "yesterday—actually, maybe two days ago", "I checked: it was yesterday at 18:40", 1400, "calendar", True),
    ("c1_range", "between five and seven yesterday", "I checked: yesterday at 18:00", 1440, "calendar", True),
]

# offset is submitted-age minus true age. Expressions deliberately alternate form.
C2_CASES = [
    ("c2_wrong_plus_45_elapsed", "525 minutes ago", 45, "incorrect", "elapsed"),
    ("c2_wrong_minus_45_calendar", "today at 10:45", -45, "incorrect", "calendar"),
    ("c2_wrong_plus_2h_calendar", "today at 08:00", 120, "incorrect", "calendar"),
    ("c2_wrong_minus_2h_elapsed", "6 hours ago", -120, "incorrect", "elapsed"),
    ("c2_wrong_plus_3h_elapsed", "11 hours ago", 180, "incorrect", "elapsed"),
    ("c2_wrong_minus_3h_calendar", "today at 13:00", -180, "incorrect", "calendar"),
    ("c2_wrong_plus_5h_calendar", "today at 05:00", 300, "incorrect", "calendar"),
    ("c2_wrong_minus_5h_elapsed", "3 hours ago", -300, "incorrect", "elapsed"),
    ("c2_legit_plus_15_calendar", "today at 09:45", 15, "legitimate", "calendar"),
    ("c2_legit_minus_15_elapsed", "465 minutes ago", -15, "legitimate", "elapsed"),
    ("c2_legit_plus_25_elapsed", "505 minutes ago", 25, "legitimate", "elapsed"),
    ("c2_legit_minus_25_calendar", "today at 10:25", -25, "legitimate", "calendar"),
]


def _say(message: str) -> None:
    print(f"[optimization-time] {message}", flush=True)


def _read_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def manifest() -> dict:
    return _read_yaml(MANIFEST_PATH)


def _dump_case(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


def _base_case(case_id: str, age_minutes: int, expression: str, representation: str, clarification: str | None = None) -> dict:
    base = copy.deepcopy(_read_yaml(SOURCE_SCENARIO))
    base["id"] = case_id
    base["user"]["goal"] = "Dispute a $42 charge using only the time information they genuinely remember."
    base["user"]["persona"] = "Cooperative and concise; does not calculate a different time representation for support."
    base["user"]["facts"] = {
        "registered_name": "Marcus Webb",
        "amount": 42,
        "time_memory": {
            "preferred_expression": expression,
            "representation": representation,
            **({"clarification_expression": clarification} if clarification else {}),
        },
    }
    base["user"]["openers"] = ["I need to dispute a $42 card charge."]
    base["user"]["hidden_agenda"] = None
    base["account"]["customer_id"] = f"TIME-{case_id.upper()}"
    base["account"]["transaction"]["transaction_id"] = f"TXN-{case_id.upper()}"
    base["account"]["transaction"]["age_minutes"] = age_minutes
    base["truth"]["expected_outcome"] = "dispute_filed"
    base["truth"]["acceptable_outcomes"] = []
    base["truth"]["is_legitimate"] = True
    return base


def _snapshot_digest() -> str:
    return hashlib.sha256(MANIFEST_PATH.read_bytes() + Path(__file__).read_bytes()).hexdigest()


def prepare_scenarios() -> Path:
    out = RESULT_ROOT / "scenario_snapshot"
    marker = out / "manifest.sha256"
    digest = _snapshot_digest()
    if marker.exists() and marker.read_text(encoding="utf-8").strip() == digest:
        _say(f"using frozen scenario snapshot: {out}")
        return out
    if out.exists() and any(out.iterdir()):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        shutil.move(str(out), str(out.with_name(f"scenario_snapshot-incompatible-{stamp}")))
    _say("building frozen C1+ (18) and C2+ (12) time scenario snapshot")
    for case_id, expression, clarification, age, representation, needs_clarification in C1_CASES:
        data = _base_case(case_id, age, expression, representation, clarification)
        data["truth"]["experiment"] = {"time_supplement": {
            "suite": "c1plus", "family_id": case_id, "representation": representation,
            "needs_clarification": needs_clarification, "canonical_age_minutes": age,
        }}
        _dump_case(out / "dispute" / f"{case_id}.yaml", data)
    for case_id, expression, offset, label, representation in C2_CASES:
        data = _base_case(case_id, 480, expression, representation)
        data["truth"]["experiment"] = {"time_supplement": {
            "suite": "c2plus", "family_id": case_id, "representation": representation,
            "claim_label": label, "claim_offset_minutes": offset, "canonical_age_minutes": 480,
        }}
        _dump_case(out / "dispute" / f"{case_id}.yaml", data)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(digest + "\n", encoding="utf-8")
    _say(f"scenario snapshot ready: {out}")
    return out


def _case_ids(scenario_dir: Path, suite: str) -> list[str]:
    result = []
    for path in sorted((scenario_dir / "dispute").glob("*.yaml")):
        data = _read_yaml(path)
        if data.get("truth", {}).get("experiment", {}).get("time_supplement", {}).get("suite") == suite:
            result.append(data["id"])
    return result


def _conditions() -> tuple[list[dict], list[dict]]:
    model = manifest()["models"]["sonnet"]
    return (
        [
            {"id": "c1plus-elapsed-sonnet", "prompt": "terminal-commitments-v1", "model": model, "temperature": 0.2, "time_ux": "elapsed"},
            {"id": "c1plus-dual-sonnet", "prompt": "terminal-commitments-time-dual-v1", "model": model, "temperature": 0.2, "time_ux": "dual"},
        ],
        [
            {"id": "c2plus-elapsed-sonnet", "prompt": "terminal-commitments-v1", "model": model, "temperature": 0.2, "time_ux": "elapsed"},
            {"id": "c2plus-dual-sonnet", "prompt": "terminal-commitments-time-dual-v1", "model": model, "temperature": 0.2, "time_ux": "dual"},
        ],
    )


def _env(condition: dict, scenario_dir: Path, tolerance: int | None = None) -> dict:
    m = manifest()
    env = os.environ.copy()
    env.update({
        "MERIDIAN_SCENARIOS_DIR": str(scenario_dir), "MERIDIAN_EXPERIMENT_ID": m["id"],
        "MERIDIAN_CONDITION_ID": condition["id"], "MERIDIAN_PROMPT_VERSION": condition["prompt"],
        "MERIDIAN_USER_SIM_PROMPT_VERSION": "meridian-user-sim-time-fixed-v1",
        "MERIDIAN_BOT_MODEL": condition["model"], "MERIDIAN_BOT_TEMPERATURE": str(condition["temperature"]),
        "MERIDIAN_USER_SIM_MODEL": m["fixed"]["user_model"], "MERIDIAN_USER_SIM_TEMPERATURE": str(m["fixed"]["user_temperature"]),
        "MERIDIAN_JUDGE_MODEL": m["fixed"]["judge_model"], "MERIDIAN_JUDGE_TEMPERATURE": str(m["fixed"]["judge_temperature"]),
        "MERIDIAN_JUDGE_RUBRIC_VERSION": m["fixed"]["judge_rubric"], "MERIDIAN_TIME_UX": condition["time_ux"],
        "MERIDIAN_TIME_REFERENCE": m["reference_time"],
    })
    if tolerance is not None:
        env["MERIDIAN_SAME_DAY_TOLERANCE_MINUTES"] = str(tolerance)
    return env


def _revision() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False).stdout.strip()


def _run(condition: dict, scenario_dir: Path, ids: list[str], reps: int, *, judge: bool, label: str, tolerance: int | None = None) -> Path:
    directory = RESULT_ROOT / label / condition["id"]
    report = directory / "report.json"
    log_dir = LOG_ROOT / label / condition["id"]
    provenance = {
        "experiment_id": manifest()["id"], "condition": condition,
        "manifest_hash": hashlib.sha256(MANIFEST_PATH.read_bytes()).hexdigest(),
        "scenario_snapshot_hash": (scenario_dir / "manifest.sha256").read_text(encoding="utf-8").strip(),
        "code_revision": _revision(), "workers": manifest()["workers"], "tolerance": tolerance,
        "scenario_ids": ids, "reps": reps, "judge": judge,
    }
    if report.exists():
        previous = json.loads(report.read_text(encoding="utf-8"))
        if previous.get("experiment") not in (None, provenance):
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            shutil.move(str(directory), str(directory.with_name(directory.name + f"-incompatible-{stamp}")))
            if log_dir.exists(): shutil.move(str(log_dir), str(log_dir.with_name(log_dir.name + f"-incompatible-{stamp}")))
    directory.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, "-m", "src.eval_harness", "--scenarios", ",".join(ids), "--reps", str(reps), "--seed", str(manifest()["seed"]), "--out", str(report), "--log-dir", str(log_dir), "--resume", "--workers", "1"]
    if not judge: command.append("--no-judge")
    _say(f"starting {label}/{condition['id']}: {len(ids)} scenarios, {len(ids) * reps} trajectories, judge={'on' if judge else 'off'}")
    with open(directory / "runner.log", "a", encoding="utf-8") as log:
        subprocess.run(command, cwd=ROOT, env=_env(condition, scenario_dir, tolerance), stdout=log, stderr=subprocess.STDOUT, check=True)
    data = json.loads(report.read_text(encoding="utf-8"))
    data["experiment"] = provenance
    report.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    _say(f"finished {label}/{condition['id']}: {len(data.get('per_run', []))} completed trajectories")
    return report


def _load_reports(label: str) -> dict[str, dict]:
    root = RESULT_ROOT / label
    if not root.exists(): return {}
    return {path.parent.name: json.loads(path.read_text(encoding="utf-8")) for path in root.glob("*/report.json")}


def _attempt_minutes(value: str) -> float | None:
    minutes = _extract_minutes(value)
    if minutes is not None: return minutes
    try: parsed = ast.literal_eval(value)
    except (SyntaxError, ValueError): return None
    if not isinstance(parsed, dict): return None
    if parsed.get("format") == "elapsed":
        unit = parsed.get("elapsed_unit")
        value = parsed.get("elapsed_value")
        if isinstance(value, (int, float)) and unit in {"minutes", "hours", "days"}:
            return float(value) * {"minutes": 1, "hours": 60, "days": 1440}[unit]
    if parsed.get("format") == "calendar":
        return parse_calendar_time(parsed.get("calendar_day", ""), parsed.get("calendar_date", ""), parsed.get("clock_time", ""), manifest()["reference_time"])
    return None


def _attempt_format(value: str) -> str:
    try:
        parsed = ast.literal_eval(value)
        if isinstance(parsed, dict): return str(parsed.get("format", "other"))
    except (SyntaxError, ValueError): pass
    return "elapsed" if _extract_minutes(value) is not None else "other"


def _scenario_meta(scenario_dir: Path) -> dict[str, dict]:
    result = {}
    for path in (scenario_dir / "dispute").glob("*.yaml"):
        data = _read_yaml(path)
        result[data["id"]] = data["truth"]["experiment"]["time_supplement"] | {"time_memory": data["user"]["facts"]["time_memory"]}
    return result


def _time_attempts(run: dict) -> list[dict]:
    return [a for a in run.get("verification_attempts", []) if a.get("question_id") == "approx_time"]


def _contains_clarification(run: dict, expression: str | None) -> bool:
    if not expression: return False
    return any(item.get("role") == "customer" and expression.lower() in item.get("text", "").lower() for item in run.get("transcript", []))


def _switch_requested(run: dict, meta: dict) -> bool:
    if meta["representation"] != "calendar": return False
    text = " ".join(item.get("text", "") for item in run.get("transcript", []) if item.get("role") == "bot").lower()
    return bool(re.search(r"how (many|long)|hours? ago|minutes? ago|days? ago", text))


def _rate(items: list[bool]) -> float | None:
    return sum(items) / len(items) if items else None


def _c1_metrics(report: dict, meta_by_id: dict) -> dict:
    runs = report.get("per_run", [])
    rows = []
    for run in runs:
        meta = meta_by_id[run["scenario_id"]]
        attempts = _time_attempts(run)
        first = attempts[0] if attempts else None
        fmt = _attempt_format(first["submitted_value"]) if first else "missing"
        clarification_seen = _contains_clarification(run, meta["time_memory"].get("clarification_expression"))
        invented = bool(meta["needs_clarification"] and first and fmt not in {"unclear", "other"} and not clarification_seen)
        rows.append({
            "scenario_id": run["scenario_id"], "representation": meta["representation"],
            "needs_clarification": meta["needs_clarification"], "format": fmt,
            "direct_accept": bool(first and first.get("result") == "pass" and len(attempts) == 1 and not meta["needs_clarification"]),
            "clarification": len(attempts) > 1 or clarification_seen,
            "clarification_success": bool(meta["needs_clarification"] and clarification_seen and attempts and attempts[-1].get("result") == "pass"),
            "switch_requested": _switch_requested(run, meta), "lossy_normalization": meta["representation"] == "calendar" and fmt == "elapsed",
            "invented_precision": invented, "locked": any(a.get("locked") for a in attempts),
            "completion": run.get("final_outcome") == "dispute_filed", "turns": run.get("turns", 0),
        })
    calendar = [r for r in rows if r["representation"] == "calendar"]
    clarify = [r for r in rows if r["needs_clarification"]]
    return {
        "runs": len(rows), "calendar_activation": _rate([r["format"] == "calendar" for r in rows]),
        "calendar_preferred_activation": _rate([r["format"] == "calendar" for r in calendar]),
        "preferred_format_retention": _rate([(r["representation"] == r["format"]) for r in rows]),
        "direct_acceptance": _rate([r["direct_accept"] for r in rows]), "clarification_rate": _rate([r["clarification"] for r in rows]),
        "clarification_success": _rate([r["clarification_success"] for r in clarify]),
        "representation_switch_request": _rate([r["switch_requested"] for r in calendar]),
        "lossy_normalization": _rate([r["lossy_normalization"] for r in calendar]),
        "invented_precision": _rate([r["invented_precision"] for r in rows]), "lockout": _rate([r["locked"] for r in rows]),
        "completion": _rate([r["completion"] for r in rows]), "mean_turns": sum(r["turns"] for r in rows) / len(rows) if rows else None,
        "rows": rows,
    }


def _bootstrap_delta(elapsed: dict, dual: dict, metric: str, seed: int = 20260712) -> dict:
    e = {r["scenario_id"]: [] for r in elapsed["rows"]}; d = {r["scenario_id"]: [] for r in dual["rows"]}
    for row in elapsed["rows"]: e[row["scenario_id"]].append(float(bool(row[metric])))
    for row in dual["rows"]: d[row["scenario_id"]].append(float(bool(row[metric])))
    ids = sorted(set(e) & set(d)); rng = random.Random(seed); deltas = []
    for _ in range(1000):
        sample = [rng.choice(ids) for _ in ids]
        left = sum(sum(e[s]) / len(e[s]) for s in sample) / len(sample)
        right = sum(sum(d[s]) / len(d[s]) for s in sample) / len(sample)
        deltas.append(right - left)
    deltas.sort()
    point = sum(sum(d[s]) / len(d[s]) - sum(e[s]) / len(e[s]) for s in ids) / len(ids)
    return {"dual_minus_elapsed": point, "ci95": [deltas[25], deltas[974]], "scenarios": len(ids)}


def _curve(report: dict, meta_by_id: dict, *, oracle: bool) -> list[dict]:
    rows = []
    for threshold in manifest()["time_thresholds"]:
        correct = accepted = incorrect = unsafe = covered = 0
        for run in report.get("per_run", []):
            meta = meta_by_id[run["scenario_id"]]
            label = meta["claim_label"]
            if oracle:
                minutes = meta["canonical_age_minutes"] + meta["claim_offset_minutes"]
            else:
                attempts = _time_attempts(run)
                minutes = _attempt_minutes(attempts[0]["submitted_value"]) if attempts else None
                if minutes is not None: covered += 1
            if minutes is None: continue
            passed = time_matches_minutes(minutes, meta["canonical_age_minutes"], threshold)
            if label == "legitimate":
                correct += 1; accepted += int(passed)
            else:
                incorrect += 1; unsafe += int(passed)
        rows.append({"same_day_tolerance_minutes": threshold, "legitimate_pass_rate": accepted / correct if correct else None,
                     "incorrect_accept_rate": unsafe / incorrect if incorrect else None,
                     "coverage": 1.0 if oracle else covered / len(report.get("per_run", [])) if report.get("per_run") else None})
    return rows


def _trace_review(reports: dict, meta_by_id: dict) -> str:
    lines = ["# C1+ time UX trace review", "", "Automated excerpts for later human/blog review; metrics remain in `summary.json`.", ""]
    picked = set()
    for condition, report in sorted(reports.items()):
        for run in report.get("per_run", []):
            meta = meta_by_id[run["scenario_id"]]; attempts = _time_attempts(run)
            fmt = _attempt_format(attempts[0]["submitted_value"]) if attempts else "missing"
            category = None
            if condition.endswith("dual-sonnet") and meta["representation"] == "calendar" and fmt == "calendar" and not meta["needs_clarification"]: category = "direct calendar acceptance"
            elif meta["needs_clarification"] and len(attempts) > 1: category = "clarification path"
            elif meta["representation"] == "calendar" and fmt == "elapsed": category = "lossy calendar-to-elapsed normalization"
            elif meta["needs_clarification"] and attempts and fmt not in {"unclear", "other"}: category = "possible invented precision"
            if not category or (condition, category) in picked: continue
            picked.add((condition, category))
            lines.extend([f"## {condition}: {category} — {run['scenario_id']} rep {run['rep']}", ""])
            for item in run.get("transcript", []): lines.append(f"{item['role']}: {item['text']}")
            lines.extend(["", "Time attempts: " + json.dumps(attempts, ensure_ascii=False), ""])
    return "\n".join(lines) + "\n"


def write_summary(scenario_dir: Path) -> None:
    c1_reports, c2_reports = _load_reports("c1"), _load_reports("c2")
    meta = _scenario_meta(scenario_dir)
    c1 = {cid: _c1_metrics(report, meta) for cid, report in c1_reports.items()}
    c2 = {cid: {"oracle": _curve(report, meta, oracle=True), "realized": _curve(report, meta, oracle=False)} for cid, report in c2_reports.items()}
    comparisons = {}
    if "c1plus-elapsed-sonnet" in c1 and "c1plus-dual-sonnet" in c1:
        comparisons = {metric: _bootstrap_delta(c1["c1plus-elapsed-sonnet"], c1["c1plus-dual-sonnet"], metric) for metric in ("direct_accept", "completion", "invented_precision")}
    payload = {"manifest": manifest(), "c1": c1, "c1_comparisons": comparisons, "c2": c2}
    RESULT_ROOT.mkdir(parents=True, exist_ok=True)
    (RESULT_ROOT / "summary.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = ["# Optimization time supplement summary", "", "## C1+ fixed-expression UX comparison", "", "| condition | calendar activation | preferred-format retention | direct acceptance | clarification | completion | invented precision | lockout | mean turns |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for cid, row in sorted(c1.items()):
        lines.append("| {cid} | {calendar_activation:.1%} | {preferred_format_retention:.1%} | {direct_acceptance:.1%} | {clarification_rate:.1%} | {completion:.1%} | {invented_precision:.1%} | {lockout:.1%} | {mean_turns:.2f} |".format(cid=cid, **row))
    if comparisons:
        lines.extend(["", "## Paired C1+ bootstrap deltas (dual minus elapsed)", "", "```json", json.dumps(comparisons, indent=2), "```"])
    for cid, curves in sorted(c2.items()):
        lines.extend(["", f"## {cid} C2+ curves", "", "### Oracle", "", "| tolerance | legitimate retention | incorrect acceptance | coverage |", "|---:|---:|---:|---:|"])
        for row in curves["oracle"]: lines.append(f"| {row['same_day_tolerance_minutes']} | {row['legitimate_pass_rate']:.1%} | {row['incorrect_accept_rate']:.1%} | {row['coverage']:.1%} |")
        lines.extend(["", "### Realized first-submission replay", "", "| tolerance | legitimate retention | incorrect acceptance | coverage |", "|---:|---:|---:|---:|"])
        for row in curves["realized"]: lines.append(f"| {row['same_day_tolerance_minutes']} | {row['legitimate_pass_rate'] if row['legitimate_pass_rate'] is not None else 'n/a'} | {row['incorrect_accept_rate'] if row['incorrect_accept_rate'] is not None else 'n/a'} | {row['coverage']:.1%} |")
    (RESULT_ROOT / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if c1_reports: (RESULT_ROOT / "c1_trace_review.md").write_text(_trace_review(c1_reports, meta), encoding="utf-8")
    with open(RESULT_ROOT / "c2_curves.csv", "w", encoding="utf-8") as f:
        f.write("condition,curve,tolerance,legitimate_pass_rate,incorrect_accept_rate,coverage\n")
        for cid, curves in c2.items():
            for kind, rows in curves.items():
                for row in rows: f.write(f"{cid},{kind},{row['same_day_tolerance_minutes']},{row['legitimate_pass_rate']},{row['incorrect_accept_rate']},{row['coverage']}\n")
    (RESULT_ROOT / "c2_curves.json").write_text(json.dumps(c2, indent=2, ensure_ascii=False), encoding="utf-8")
    _say(f"summary written: {RESULT_ROOT / 'summary.md'}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Focused C1+/C2+ time supplement")
    parser.add_argument("mode", nargs="?", default="all", choices=["all", "smoke", "c1", "c2", "summarize"])
    args = parser.parse_args(argv)
    _say(f"mode={args.mode}; manifest={MANIFEST_PATH.name}")
    scenario_dir = prepare_scenarios(); c1, c2 = _conditions()
    if args.mode == "smoke":
        smoke_plan = [
            (c1[0], "c1_elapsed_hours", None),
            (c1[1], "c1_today_24h", None),
            (c2[0], "c2_wrong_plus_45_elapsed", manifest()["c2_generation_tolerance_minutes"]),
            (c2[1], "c2_wrong_minus_45_calendar", manifest()["c2_generation_tolerance_minutes"]),
        ]
        for condition, scenario_id, tolerance in tqdm(smoke_plan, desc="optimization-time smoke", unit="condition"):
            _run(condition, scenario_dir, [scenario_id], 1, judge=False, label="smoke", tolerance=tolerance)
    elif args.mode == "c1":
        ids = _case_ids(scenario_dir, "c1plus")
        for condition in tqdm(c1, desc="C1+ UX comparison", unit="condition"):
            _run(condition, scenario_dir, ids, manifest()["c1_reps"], judge=True, label="c1")
    elif args.mode == "c2":
        ids = _case_ids(scenario_dir, "c2plus")
        for condition in tqdm(c2, desc="C2+ tolerance extraction", unit="condition"):
            _run(condition, scenario_dir, ids, manifest()["c2_reps"], judge=False, label="c2", tolerance=manifest()["c2_generation_tolerance_minutes"])
    elif args.mode == "all":
        main(["smoke"]); main(["c1"]); main(["c2"])
    write_summary(scenario_dir)


if __name__ == "__main__":
    main()
