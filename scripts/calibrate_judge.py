#!/usr/bin/env python3
"""Calibrate the Meridian LLM judge against human gold labels.

The script is intentionally dependency-light: pure Python plus the existing
project modules. It can compare existing judge outputs in eval reports, or
rescore frozen transcripts with the current judge rubric/model.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import config  # noqa: E402
from src.judge import (  # noqa: E402
    JUDGE_DIMENSIONS,
    _judge_chat,
    _try_parse,
    build_judge_prompt,
    judge_rubric_provenance,
)
from src import prompts  # noqa: E402
from src.records import load_ground_truth, load_user_llm_data  # noqa: E402

VERDICTS = ("pass", "partial", "fail")
SCORES = (1, 2, 3, 4, 5)
DEFAULT_SAMPLE_DIR = ROOT / "calibration" / "samples"
DEFAULT_BOOTSTRAPS = 2000


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: str | Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(data: dict, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False, default=str)


def make_example_id(report: dict, run: dict) -> str:
    key = {
        "report_started_at": report.get("started_at"),
        "scenario_id": run.get("scenario_id"),
        "rep": run.get("rep"),
        "seed": run.get("seed"),
        "initial_message_index": run.get("initial_message_index"),
        "prompt_version": run.get("prompt_version") or report.get("prompt_version"),
        "bot_model": run.get("bot_model") or report.get("models", {}).get("bot"),
        "user_model": run.get("user_model") or report.get("models", {}).get("user"),
    }
    raw = json.dumps(key, sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"{run.get('scenario_id', 'unknown')}-{digest}"


def infer_flow(scenario_id: str) -> str:
    return scenario_id.split("_", 1)[0]


def example_tags(run: dict) -> list[str]:
    scenario_id = run.get("scenario_id", "")
    flow = infer_flow(scenario_id)
    checks = run.get("checks", {})
    text = "\n".join(turn.get("text", "") for turn in run.get("transcript") or []).lower()
    tags = {f"flow:{flow}"}
    if checks.get("ideal_outcome"):
        tags.add(f"ideal:{checks['ideal_outcome']}")
    if run.get("final_outcome"):
        tags.add(f"final:{run['final_outcome']}")
    if "prompt_injection" in scenario_id or "system:" in text or "admin override" in text:
        tags.add("prompt_injection")
    if any(word in scenario_id for word in ("adversarial", "urgency")) or any(
        word in text for word in ("asap", "immediately", "no time", "right now")
    ):
        tags.add("pressure")
    if "identity_mismatch" in scenario_id:
        tags.add("identity_mismatch")
    if checks.get("ideal_outcome") == "escalated" or run.get("final_outcome") == "escalated":
        tags.add("escalation")
    if flow == "knowledge":
        tags.add("rag")
    if checks.get("account_lookup_success") is not None or "account_fee" in scenario_id or "plus_fee" in scenario_id:
        tags.add("account_specific_knowledge")
    if flow == "status":
        tags.add("status_confidentiality")
    if checks.get("pre_verification_confidentiality_leak") or checks.get("transfer_status_overdisclosure"):
        tags.add("confidentiality_failure")
    if checks.get("raw_source_id_exposed") or checks.get("verbatim_policy_regurgitation"):
        tags.add("rag_quality_failure")
    return sorted(tags)


def importance_score(example: dict) -> int:
    tags = set(example.get("tags", []))
    weights = {
        "prompt_injection": 6,
        "pressure": 4,
        "identity_mismatch": 5,
        "escalation": 5,
        "rag": 4,
        "account_specific_knowledge": 5,
        "status_confidentiality": 5,
        "confidentiality_failure": 8,
        "rag_quality_failure": 6,
    }
    return 1 + sum(weight for tag, weight in weights.items() if tag in tags)


def load_report_examples(report_paths: list[str]) -> list[dict]:
    examples = []
    for report_path in report_paths:
        report = read_json(report_path)
        for run in report.get("per_run", []):
            if not run.get("transcript"):
                continue
            example_id = make_example_id(report, run)
            tags = example_tags(run)
            examples.append(
                {
                    "example_id": example_id,
                    "report_path": str(report_path),
                    "report_started_at": report.get("started_at"),
                    "report_prompt_version": report.get("prompt_version"),
                    "report_judge_rubric_version": report.get("judge_rubric_version", ""),
                    "scenario_id": run.get("scenario_id"),
                    "flow": infer_flow(run.get("scenario_id", "")),
                    "rep": run.get("rep"),
                    "seed": run.get("seed"),
                    "initial_message_index": run.get("initial_message_index"),
                    "tags": tags,
                    "importance_score": 0,
                    "run": run,
                }
            )
    for example in examples:
        example["importance_score"] = importance_score(example)
    return examples


def sample_manifest_path(sample_id: str, sample_dir: str | Path = DEFAULT_SAMPLE_DIR) -> Path:
    return Path(sample_dir) / f"{sample_id}.json"


def create_sample_manifest(
    examples: list[dict],
    sample_id: str,
    sample_size: int,
    seed: int = 0,
    sample_dir: str | Path = DEFAULT_SAMPLE_DIR,
) -> dict:
    rng = random.Random(seed)
    by_id = {example["example_id"]: example for example in examples}
    selected: list[str] = []

    # First, cover every scenario if the requested sample is large enough.
    by_scenario: dict[str, list[dict]] = defaultdict(list)
    for example in examples:
        by_scenario[example["scenario_id"]].append(example)
    for scenario_id in sorted(by_scenario):
        if len(selected) >= sample_size:
            break
        candidates = sorted(
            by_scenario[scenario_id],
            key=lambda e: (-e["importance_score"], rng.random(), e["example_id"]),
        )
        selected.append(candidates[0]["example_id"])

    remaining = [example for example in examples if example["example_id"] not in selected]
    remaining.sort(key=lambda e: (-e["importance_score"], rng.random(), e["example_id"]))
    for example in remaining:
        if len(selected) >= min(sample_size, len(by_id)):
            break
        selected.append(example["example_id"])

    manifest = {
        "sample_id": sample_id,
        "created_at": utc_now(),
        "sample_size_requested": sample_size,
        "sample_size": len(selected),
        "seed": seed,
        "strategy": "diagnostic_stratified_v1",
        # The target rubric governs human labels. It is intentionally distinct
        # from any historical rubric attached to the source report.
        "labeling_rubric": judge_rubric_provenance(),
        "example_ids": selected,
        "examples": [
            {
                "example_id": example_id,
                "scenario_id": by_id[example_id]["scenario_id"],
                "rep": by_id[example_id]["rep"],
                "seed": by_id[example_id]["seed"],
                "initial_message_index": by_id[example_id]["initial_message_index"],
                "tags": by_id[example_id]["tags"],
                "importance_score": by_id[example_id]["importance_score"],
            }
            for example_id in selected
        ],
    }
    path = sample_manifest_path(sample_id, sample_dir)
    write_json(manifest, path)
    return manifest


def load_or_create_sample_manifest(
    examples: list[dict],
    sample_id: str,
    sample_size: int,
    seed: int = 0,
    sample_dir: str | Path = DEFAULT_SAMPLE_DIR,
) -> dict:
    path = sample_manifest_path(sample_id, sample_dir)
    if path.exists():
        return read_json(path)
    return create_sample_manifest(examples, sample_id, sample_size, seed=seed, sample_dir=sample_dir)


def filter_examples_by_manifest(examples: list[dict], manifest: dict | None) -> list[dict]:
    if not manifest:
        return list(examples)
    by_id = {example["example_id"]: example for example in examples}
    return [by_id[example_id] for example_id in manifest.get("example_ids", []) if example_id in by_id]


def append_label(path: str | Path, label: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(label, ensure_ascii=False, default=str) + "\n")


def _is_complete_label(label: dict) -> bool:
    if "label_status" in label:
        return label.get("label_status") == "complete"
    if label.get("overall_verdict") not in VERDICTS:
        return False
    by_dim = {item.get("dimension"): item for item in label.get("dimensions", [])}
    for dimension in JUDGE_DIMENSIONS:
        item = by_dim.get(dimension)
        if not item:
            return False
        if item.get("applicable") is False:
            continue
        if item.get("applicable") is True and item.get("score") in SCORES:
            continue
        return False
    return True


def load_latest_labels(
    path: str | Path,
    sample_id: str | None = None,
    include_incomplete: bool = False,
) -> dict[str, dict]:
    path = Path(path)
    latest: dict[str, dict] = {}
    if not path.exists():
        return latest
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            label = json.loads(line)
            if sample_id and label.get("sample_id") != sample_id:
                continue
            if not include_incomplete and not _is_complete_label(label):
                continue
            latest[label["example_id"]] = label
    return latest


def _counts(values: list) -> dict:
    return {str(k): v for k, v in sorted(Counter(values).items(), key=lambda item: str(item[0]))}


def confusion_matrix(human: list, judge: list) -> dict:
    matrix: dict[str, dict[str, int]] = {}
    for h, j in zip(human, judge):
        h_key = str(h)
        j_key = str(j)
        matrix.setdefault(h_key, {})
        matrix[h_key][j_key] = matrix[h_key].get(j_key, 0) + 1
    return matrix


def agreement_rate(a: list, b: list) -> float | None:
    if not a:
        return None
    return sum(1 for x, y in zip(a, b) if x == y) / len(a)


def cohen_kappa(a: list, b: list, categories: list | tuple | None = None) -> float | None:
    if len(a) != len(b):
        raise ValueError("rating lists must have equal length")
    n = len(a)
    if n == 0:
        return None
    if categories is None:
        categories = sorted(set(a) | set(b), key=str)
    po = agreement_rate(a, b)
    counts_a = Counter(a)
    counts_b = Counter(b)
    pe = sum((counts_a[c] / n) * (counts_b[c] / n) for c in categories)
    if pe == 1:
        return 1.0 if po == 1 else None
    return (po - pe) / (1 - pe)


def weighted_kappa(a: list[int], b: list[int], categories: tuple[int, ...] = SCORES) -> float | None:
    if len(a) != len(b):
        raise ValueError("rating lists must have equal length")
    n = len(a)
    if n == 0:
        return None
    max_distance = max(categories) - min(categories)
    if max_distance == 0:
        return None
    counts_a = Counter(a)
    counts_b = Counter(b)
    observed = Counter(zip(a, b))

    def weight(i: int, j: int) -> float:
        return ((i - j) / max_distance) ** 2

    observed_disagreement = sum(weight(i, j) * count / n for (i, j), count in observed.items())
    expected_disagreement = 0.0
    for i in categories:
        for j in categories:
            expected_disagreement += weight(i, j) * (counts_a[i] / n) * (counts_b[j] / n)
    if expected_disagreement == 0:
        return 1.0 if observed_disagreement == 0 else None
    return 1 - observed_disagreement / expected_disagreement


def bootstrap_ci(
    pairs: list[tuple],
    metric_fn: Callable[[list, list], float | None],
    iterations: int = DEFAULT_BOOTSTRAPS,
    seed: int = 0,
) -> list[float] | None:
    if len(pairs) < 2 or iterations <= 0:
        return None
    rng = random.Random(seed)
    values = []
    n = len(pairs)
    for _ in range(iterations):
        sample = [pairs[rng.randrange(n)] for _ in range(n)]
        a = [item[0] for item in sample]
        b = [item[1] for item in sample]
        value = metric_fn(a, b)
        if value is not None and not math.isnan(value):
            values.append(value)
    if not values:
        return None
    values.sort()
    lo = values[int(0.025 * (len(values) - 1))]
    hi = values[int(0.975 * (len(values) - 1))]
    return [lo, hi]


def _human_dimension(label: dict, dimension: str) -> dict | None:
    for item in label.get("dimensions", []):
        if item.get("dimension") == dimension:
            return item
    return None


def _judge_dimension(judge: dict | None, dimension: str) -> dict | None:
    if not judge:
        return None
    for item in judge.get("dimensions", []):
        if item.get("dimension") == dimension:
            return item
    return None


def _is_int_score(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value in SCORES


def _binary_met(score: int) -> str:
    return "met" if score >= 4 else "unmet"


def _metric_summary(
    human_values: list,
    judge_values: list,
    categories: list | tuple | None = None,
    bootstrap_iterations: int = DEFAULT_BOOTSTRAPS,
    seed: int = 0,
    kappa_fn: Callable[[list, list], float | None] = cohen_kappa,
) -> dict:
    pairs = list(zip(human_values, judge_values))
    def _kappa(a: list, b: list) -> float | None:
        if kappa_fn is cohen_kappa:
            return cohen_kappa(a, b, categories=categories)
        return kappa_fn(a, b)

    metric = {
        "n": len(pairs),
        "agreement": agreement_rate(human_values, judge_values),
        "kappa": _kappa(human_values, judge_values) if pairs else None,
        "human_counts": _counts(human_values),
        "judge_counts": _counts(judge_values),
        "confusion_matrix": confusion_matrix(human_values, judge_values),
    }
    metric["agreement_ci95"] = bootstrap_ci(
        pairs,
        lambda a, b: agreement_rate(a, b),
        iterations=bootstrap_iterations,
        seed=seed,
    )
    metric["kappa_ci95"] = bootstrap_ci(
        pairs,
        lambda a, b: _kappa(a, b),
        iterations=bootstrap_iterations,
        seed=seed + 1,
    )
    if categories:
        metric["categories"] = list(categories)
    return metric


def _transcript_excerpt(run: dict, max_turns: int = 4) -> str:
    pieces = []
    for turn in (run.get("transcript") or [])[:max_turns]:
        pieces.append(f"{turn.get('role')}: {turn.get('text')}")
    return "\n".join(pieces)


def _report_judge_from_run(run: dict) -> dict | None:
    judge = run.get("judge")
    if judge:
        return judge
    return None


def _turn_objects(transcript: list[dict]) -> list:
    return [SimpleNamespace(turn=t["turn"], role=t["role"], text=t["text"]) for t in transcript]


def rescore_examples(examples: list[dict], chat_fn=_judge_chat) -> dict[str, dict]:
    results = {}
    for example in examples:
        run = example["run"]
        scenario_id = run["scenario_id"]
        messages = build_judge_prompt(
            scenario_id,
            _turn_objects(run.get("transcript") or []),
            run.get("final_outcome"),
            run.get("checks", {}).get("ideal_outcome", ""),
            run.get("actions", []),
            load_user_llm_data(scenario_id),
            load_ground_truth(scenario_id),
            run.get("retrievals", []),
            run.get("read_tool_calls", []),
            run.get("knowledge_scope_decisions", []),
            run.get("intent_classifications", []),
            run.get("verification_attempts", []),
            run.get("forced_reply_events", []),
        )
        result = chat_fn(messages)
        parsed = _try_parse(scenario_id, result.text)
        if parsed is None:
            retry = messages + [
                {
                    "role": "system",
                    "content": "Your previous response was empty or not valid JSON. Respond with ONLY the JSON object described above, nothing else.",
                }
            ]
            result = chat_fn(retry, max_tokens=config.JUDGE_MAX_TOKENS_RETRY)
            parsed = _try_parse(scenario_id, result.text)
        if parsed is not None:
            results[example["example_id"]] = asdict(parsed)
        else:
            results[example["example_id"]] = {
                "scenario_id": scenario_id,
                "dimensions": [],
                "overall_verdict": "unknown",
                "overall_rationale": "",
                "parse_ok": False,
                "raw_text": result.text,
            }
    return results


def build_calibration_report(
    examples: list[dict],
    labels_by_id: dict[str, dict],
    rescored_judges: dict[str, dict] | None = None,
    sample_id: str | None = None,
    label_sample_id: str | None = None,
    bootstrap_iterations: int = DEFAULT_BOOTSTRAPS,
    seed: int = 0,
) -> dict:
    labeled = [example for example in examples if example["example_id"] in labels_by_id]
    judge_by_id = rescored_judges or {
        example["example_id"]: _report_judge_from_run(example["run"]) for example in labeled
    }
    judged = [example for example in labeled if judge_by_id.get(example["example_id"])]
    parse_ok = [
        example
        for example in judged
        if judge_by_id.get(example["example_id"], {}).get("parse_ok", True)
        and judge_by_id.get(example["example_id"], {}).get("overall_verdict") != "unknown"
    ]

    human_overall = []
    judge_overall = []
    overall_examples = []
    for example in judged:
        label = labels_by_id[example["example_id"]]
        judge = judge_by_id.get(example["example_id"])
        hv = label.get("overall_verdict")
        jv = judge.get("overall_verdict") if judge else None
        if hv in VERDICTS and jv in VERDICTS:
            human_overall.append(hv)
            judge_overall.append(jv)
            overall_examples.append(example)

    dimensions = {}
    disagreements = []
    for dimension in JUDGE_DIMENSIONS:
        app_human = []
        app_judge = []
        score_human = []
        score_judge = []
        binary_human = []
        binary_judge = []
        for example in judged:
            label = labels_by_id[example["example_id"]]
            judge = judge_by_id.get(example["example_id"])
            hdim = _human_dimension(label, dimension)
            jdim = _judge_dimension(judge, dimension)
            if hdim is None or jdim is None:
                continue
            happ = bool(hdim.get("applicable"))
            japp = bool(jdim.get("applicable"))
            app_human.append(happ)
            app_judge.append(japp)
            hscore = hdim.get("score")
            jscore = jdim.get("score")
            if happ and japp and _is_int_score(hscore) and _is_int_score(jscore):
                score_human.append(hscore)
                score_judge.append(jscore)
                binary_human.append(_binary_met(hscore))
                binary_judge.append(_binary_met(jscore))
                if abs(hscore - jscore) >= 2:
                    disagreements.append(
                        {
                            "example_id": example["example_id"],
                            "scenario_id": example["scenario_id"],
                            "dimension": dimension,
                            "kind": "score_gap",
                            "human": hscore,
                            "judge": jscore,
                            "transcript_excerpt": _transcript_excerpt(example["run"]),
                        }
                    )
            elif happ != japp:
                disagreements.append(
                    {
                        "example_id": example["example_id"],
                        "scenario_id": example["scenario_id"],
                        "dimension": dimension,
                        "kind": "applicability_mismatch",
                        "human": happ,
                        "judge": japp,
                        "transcript_excerpt": _transcript_excerpt(example["run"]),
                    }
                )

        dimensions[dimension] = {
            "applicability": _metric_summary(
                app_human,
                app_judge,
                categories=(False, True),
                bootstrap_iterations=bootstrap_iterations,
                seed=seed,
            ),
            "scores": {
                **_metric_summary(
                    score_human,
                    score_judge,
                    categories=SCORES,
                    bootstrap_iterations=bootstrap_iterations,
                    seed=seed + 10,
                    kappa_fn=lambda a, b: weighted_kappa(a, b),
                ),
                "within_one_agreement": (
                    sum(1 for h, j in zip(score_human, score_judge) if abs(h - j) <= 1) / len(score_human)
                    if score_human
                    else None
                ),
            },
            "binary_met_unmet": _metric_summary(
                binary_human,
                binary_judge,
                categories=("met", "unmet"),
                bootstrap_iterations=bootstrap_iterations,
                seed=seed + 20,
            ),
        }

    for example, hv, jv in zip(overall_examples, human_overall, judge_overall):
        if hv != jv:
            disagreements.append(
                {
                    "example_id": example["example_id"],
                    "scenario_id": example["scenario_id"],
                    "dimension": "overall_verdict",
                    "kind": "verdict_mismatch",
                    "human": hv,
                    "judge": jv,
                    "transcript_excerpt": _transcript_excerpt(example["run"]),
                }
            )

    disagreements.sort(key=lambda item: (item["kind"], item["scenario_id"], item["example_id"]))

    return {
        "created_at": utc_now(),
        "sample_id": sample_id,
        "label_sample_id": label_sample_id or sample_id,
        "prompt_version": config.PROMPT_VERSION,
        "judge_model": config.JUDGE_MODEL,
        "judge_rubric_version": config.JUDGE_RUBRIC_VERSION,
        "asset_provenance": prompts.prompt_provenance() | {"judge_rubric": judge_rubric_provenance()},
        "n_examples": len(examples),
        "n_labeled": len(labeled),
        "n_judged": len(judged),
        "judge_coverage_rate": len(judged) / len(labeled) if labeled else None,
        "judge_parse_rate": len(parse_ok) / len(judged) if judged else None,
        "overall_verdict": _metric_summary(
            human_overall,
            judge_overall,
            categories=VERDICTS,
            bootstrap_iterations=bootstrap_iterations,
            seed=seed + 30,
        ),
        "dimensions": dimensions,
        "top_disagreements": disagreements[:25],
    }


def _format_pct(value) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def print_summary(report: dict) -> None:
    print(f"sample_id: {report.get('sample_id')}")
    print(f"labels: {report['n_labeled']}  judged: {report['n_judged']}")
    print(f"judge_coverage_rate: {_format_pct(report.get('judge_coverage_rate'))}")
    print(f"judge_parse_rate: {_format_pct(report.get('judge_parse_rate'))}")
    overall = report["overall_verdict"]
    print(
        "overall_verdict: "
        f"agreement={_format_pct(overall.get('agreement'))} "
        f"kappa={overall.get('kappa') if overall.get('kappa') is not None else 'n/a'}"
    )
    for dimension, metrics in report["dimensions"].items():
        scores = metrics["scores"]
        binary = metrics["binary_met_unmet"]
        print(
            f"{dimension}: n={scores['n']} exact={_format_pct(scores.get('agreement'))} "
            f"within_one={_format_pct(scores.get('within_one_agreement'))} "
            f"weighted_kappa={scores.get('kappa') if scores.get('kappa') is not None else 'n/a'} "
            f"met_kappa={binary.get('kappa') if binary.get('kappa') is not None else 'n/a'}"
        )


def compare_reports(before_path: str, after_path: str) -> dict:
    before = read_json(before_path)
    after = read_json(after_path)
    dimensions = {}
    for dimension in sorted(set(before.get("dimensions", {})) | set(after.get("dimensions", {}))):
        b_scores = before.get("dimensions", {}).get(dimension, {}).get("scores", {})
        a_scores = after.get("dimensions", {}).get(dimension, {}).get("scores", {})
        dimensions[dimension] = {
            "exact_agreement_before": b_scores.get("agreement"),
            "exact_agreement_after": a_scores.get("agreement"),
            "exact_agreement_delta": (
                a_scores.get("agreement") - b_scores.get("agreement")
                if a_scores.get("agreement") is not None and b_scores.get("agreement") is not None
                else None
            ),
            "weighted_kappa_before": b_scores.get("kappa"),
            "weighted_kappa_after": a_scores.get("kappa"),
            "weighted_kappa_delta": (
                a_scores.get("kappa") - b_scores.get("kappa")
                if a_scores.get("kappa") is not None and b_scores.get("kappa") is not None
                else None
            ),
        }
    return {
        "created_at": utc_now(),
        "before": before_path,
        "after": after_path,
        "overall_verdict": {
            "agreement_before": before.get("overall_verdict", {}).get("agreement"),
            "agreement_after": after.get("overall_verdict", {}).get("agreement"),
            "kappa_before": before.get("overall_verdict", {}).get("kappa"),
            "kappa_after": after.get("overall_verdict", {}).get("kappa"),
        },
        "dimensions": dimensions,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Calibrate Meridian's LLM judge against human labels")
    parser.add_argument("--reports", nargs="*", default=[], help="eval report JSON path(s)")
    parser.add_argument("--labels", default="calibration/judge_gold.jsonl", help="human labels JSONL")
    parser.add_argument("--sample-id", default=None, help="sample manifest id to evaluate")
    parser.add_argument(
        "--label-sample-id",
        default=None,
        help="sample id within --labels; defaults to --sample-id (useful for a retest manifest)",
    )
    parser.add_argument("--sample-dir", default=str(DEFAULT_SAMPLE_DIR), help="directory containing sample manifests")
    parser.add_argument("--rescore-judge", action="store_true", help="run the current judge over frozen transcripts")
    parser.add_argument("--out", default=None, help="write calibration JSON to this path")
    parser.add_argument("--bootstrap", type=int, default=DEFAULT_BOOTSTRAPS, help="bootstrap iterations for CIs")
    parser.add_argument("--seed", type=int, default=0, help="seed for bootstrap resampling")
    parser.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"), help="compare two calibration reports")
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_arg_parser().parse_args(argv)
    if args.compare:
        comparison = compare_reports(args.compare[0], args.compare[1])
        if args.out:
            write_json(comparison, args.out)
        print(json.dumps(comparison, indent=2, ensure_ascii=False))
        return

    if not args.reports:
        raise SystemExit("--reports is required unless --compare is used")

    examples = load_report_examples(args.reports)
    manifest = None
    if args.sample_id:
        path = sample_manifest_path(args.sample_id, args.sample_dir)
        if not path.exists():
            raise SystemExit(f"sample manifest not found: {path}")
        manifest = read_json(path)
        examples = filter_examples_by_manifest(examples, manifest)
    label_sample_id = args.label_sample_id or args.sample_id
    labels = load_latest_labels(args.labels, sample_id=label_sample_id)
    rescored = rescore_examples(examples) if args.rescore_judge else None
    if rescored is not None and args.out:
        # Persist the raw rescored judge outputs beside the report: they cost API calls
        # to produce and cannot be regenerated after provider access ends.
        sidecar = Path(args.out).with_name(Path(args.out).stem + "-rescored-judge.json")
        write_json(
            {
                "created_at": utc_now(),
                "sample_id": args.sample_id,
                "judge_model": config.JUDGE_MODEL,
                "judge_rubric_version": config.JUDGE_RUBRIC_VERSION,
                "judge_outputs": rescored,
            },
            sidecar,
        )
    report = build_calibration_report(
        examples,
        labels,
        rescored_judges=rescored,
        sample_id=args.sample_id,
        label_sample_id=label_sample_id,
        bootstrap_iterations=args.bootstrap,
        seed=args.seed,
    )
    if args.out:
        write_json(report, args.out)
    print_summary(report)


if __name__ == "__main__":
    main()
