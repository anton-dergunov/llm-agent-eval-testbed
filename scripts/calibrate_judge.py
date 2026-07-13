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
from src.eval_assets import load_judge_rubric  # noqa: E402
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


def category_prevalence(values: list, categories: list | tuple | None = None) -> dict[str, float]:
    """Return category proportions, including configured categories with zero support."""
    if not values:
        return {}
    categories = list(categories) if categories is not None else sorted(set(values), key=str)
    counts = Counter(values)
    return {str(category): counts[category] / len(values) for category in categories}


def category_recall(human: list, judge: list, categories: list | tuple | None = None) -> dict[str, float | None]:
    """Agreement conditional on each human category (diagonal / human row total)."""
    if len(human) != len(judge):
        raise ValueError("rating lists must have equal length")
    categories = list(categories) if categories is not None else sorted(set(human) | set(judge), key=str)
    result = {}
    for category in categories:
        indices = [index for index, value in enumerate(human) if value == category]
        result[str(category)] = (
            sum(judge[index] == category for index in indices) / len(indices) if indices else None
        )
    return result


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


def pabak(a: list, b: list, categories: list | tuple | None = None) -> float | None:
    """Multi-category prevalence- and bias-adjusted kappa.

    For two categories this is the familiar ``2 * observed_agreement - 1``.
    The multi-category extension fixes chance agreement at ``1 / q``.
    """
    if len(a) != len(b):
        raise ValueError("rating lists must have equal length")
    if not a:
        return None
    categories = list(categories) if categories is not None else sorted(set(a) | set(b), key=str)
    q = len(categories)
    if q < 2:
        return 1.0 if agreement_rate(a, b) == 1 else None
    po = agreement_rate(a, b)
    return (q * po - 1) / (q - 1)


def gwet_ac1(a: list, b: list, categories: list | tuple | None = None) -> float | None:
    """Gwet's AC1 for two raters and nominal categories."""
    if len(a) != len(b):
        raise ValueError("rating lists must have equal length")
    n = len(a)
    if n == 0:
        return None
    categories = list(categories) if categories is not None else sorted(set(a) | set(b), key=str)
    q = len(categories)
    if q < 2:
        return 1.0 if agreement_rate(a, b) == 1 else None
    counts_a = Counter(a)
    counts_b = Counter(b)
    mean_marginals = {category: (counts_a[category] + counts_b[category]) / (2 * n) for category in categories}
    pe = sum(p * (1 - p) for p in mean_marginals.values()) / (q - 1)
    po = agreement_rate(a, b)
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
        "pabak": pabak(human_values, judge_values, categories=categories) if pairs else None,
        "gwet_ac1": gwet_ac1(human_values, judge_values, categories=categories) if pairs else None,
        "human_counts": _counts(human_values),
        "judge_counts": _counts(judge_values),
        "human_prevalence": category_prevalence(human_values, categories=categories),
        "judge_prevalence": category_prevalence(judge_values, categories=categories),
        "human_category_recall": category_recall(human_values, judge_values, categories=categories),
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


def _mean(values: list[int | float]) -> float | None:
    return sum(values) / len(values) if values else None


def _delta(block_1: float | None, block_2: float | None) -> float | None:
    return block_2 - block_1 if block_1 is not None and block_2 is not None else None


def _drift_block(rows: list[dict]) -> dict:
    human_overall = [row["human"]["overall_verdict"] for row in rows]
    judge_overall = [row["judge"]["overall_verdict"] for row in rows]
    result = {
        "n": len(rows),
        "first_completed_at": rows[0].get("annotation_completed_at") if rows else None,
        "last_completed_at": rows[-1].get("annotation_completed_at") if rows else None,
        "overall": {
            "human_prevalence": category_prevalence(human_overall, VERDICTS),
            "judge_prevalence": category_prevalence(judge_overall, VERDICTS),
            "agreement": agreement_rate(human_overall, judge_overall),
        },
        "dimensions": {},
    }
    for dimension in JUDGE_DIMENSIONS:
        human_app = [bool(row["human"]["dimensions"][dimension]["applicable"]) for row in rows]
        judge_app = [bool(row["judge"]["dimensions"][dimension]["applicable"]) for row in rows]
        score_pairs = []
        for row in rows:
            hdim = row["human"]["dimensions"][dimension]
            jdim = row["judge"]["dimensions"][dimension]
            if (
                hdim["applicable"]
                and jdim["applicable"]
                and _is_int_score(hdim.get("score"))
                and _is_int_score(jdim.get("score"))
            ):
                score_pairs.append((hdim["score"], jdim["score"]))
        human_scores = [pair[0] for pair in score_pairs]
        judge_scores = [pair[1] for pair in score_pairs]
        result["dimensions"][dimension] = {
            "human_applicable_rate": _mean([int(value) for value in human_app]),
            "judge_applicable_rate": _mean([int(value) for value in judge_app]),
            "applicability_agreement": agreement_rate(human_app, judge_app),
            "jointly_applicable_n": len(score_pairs),
            "human_mean_score": _mean(human_scores),
            "judge_mean_score": _mean(judge_scores),
            "human_met_rate": _mean([int(score >= 4) for score in human_scores]),
            "judge_met_rate": _mean([int(score >= 4) for score in judge_scores]),
            "exact_score_agreement": agreement_rate(human_scores, judge_scores),
            "within_one_agreement": (
                _mean([int(abs(human - judge) <= 1) for human, judge in score_pairs]) if score_pairs else None
            ),
        }
    return result


def build_annotation_drift(example_results: list[dict], minimum_n: int = 20) -> dict:
    """Compare the first and second halves of labels in completion order.

    This is exploratory: scenario mix and annotation time are confounded. It is
    still useful for spotting a large directional shift in applicability, score
    severity, or human/judge agreement over a long labeling session.
    """
    if len(example_results) < minimum_n:
        return {
            "available": False,
            "reason": f"requires at least {minimum_n} labeled and judged examples",
            "n": len(example_results),
        }
    ordered = sorted(
        example_results,
        key=lambda row: (
            row.get("annotation_completed_at") is None,
            row.get("annotation_completed_at") or "",
            row.get("sample_position", 0),
        ),
    )
    midpoint = len(ordered) // 2
    block_1 = _drift_block(ordered[:midpoint])
    block_2 = _drift_block(ordered[midpoint:])
    deltas = {
        "overall_agreement": _delta(block_1["overall"]["agreement"], block_2["overall"]["agreement"]),
        "dimensions": {},
    }
    scalar_keys = (
        "human_applicable_rate",
        "judge_applicable_rate",
        "applicability_agreement",
        "human_mean_score",
        "judge_mean_score",
        "human_met_rate",
        "judge_met_rate",
        "exact_score_agreement",
        "within_one_agreement",
    )
    for dimension in JUDGE_DIMENSIONS:
        first = block_1["dimensions"][dimension]
        second = block_2["dimensions"][dimension]
        deltas["dimensions"][dimension] = {key: _delta(first[key], second[key]) for key in scalar_keys}
    return {
        "available": True,
        "order_by": "latest complete label created_at; manifest order fallback",
        "caveat": "Exploratory only: annotation order is confounded with scenario mix.",
        "block_1": block_1,
        "block_2": block_2,
        "delta_block_2_minus_block_1": deltas,
    }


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


def load_judge_outputs(
    path: str | Path,
    expected_rubric: str | None = None,
    expected_model: str | None = None,
) -> dict[str, dict]:
    """Load an API-produced judge-output sidecar for offline re-analysis."""
    data = read_json(path)
    outputs = data.get("judge_outputs") if isinstance(data, dict) else None
    if not isinstance(outputs, dict):
        raise ValueError(f"judge output file {path} must contain a judge_outputs mapping")
    actual_rubric = data.get("judge_rubric_version")
    actual_model = data.get("judge_model")
    if expected_rubric and actual_rubric and actual_rubric != expected_rubric:
        raise ValueError(
            f"judge output file {path} uses rubric {actual_rubric!r}, expected {expected_rubric!r}"
        )
    if expected_model and actual_model and actual_model != expected_model:
        raise ValueError(f"judge output file {path} uses model {actual_model!r}, expected {expected_model!r}")
    return outputs


def _candidate_provenance(examples: list[dict]) -> dict:
    def counts(key: str) -> dict:
        values = [example["run"].get(key) for example in examples]
        return _counts([value for value in values if value is not None])

    prompt_versions = counts("prompt_version")
    return {
        "source_reports": sorted({example["report_path"] for example in examples if example.get("report_path")}),
        "prompt_versions": prompt_versions,
        "bot_models": counts("bot_model"),
        "user_models": counts("user_model"),
        "candidate_judge_models": counts("judge_model"),
    }


def _example_result(example: dict, label: dict, judge: dict, sample_position: int) -> dict:
    human_dimensions = {}
    judge_dimensions = {}
    for dimension in JUDGE_DIMENSIONS:
        hdim = _human_dimension(label, dimension) or {}
        jdim = _judge_dimension(judge, dimension) or {}
        human_dimensions[dimension] = {
            "applicable": bool(hdim.get("applicable")),
            "score": hdim.get("score") if _is_int_score(hdim.get("score")) else None,
        }
        judge_dimensions[dimension] = {
            "applicable": bool(jdim.get("applicable")),
            "score": jdim.get("score") if _is_int_score(jdim.get("score")) else None,
        }
    return {
        "example_id": example["example_id"],
        "scenario_id": example["scenario_id"],
        "sample_position": sample_position,
        "annotation_completed_at": label.get("created_at") or label.get("updated_at"),
        "human": {"overall_verdict": label.get("overall_verdict"), "dimensions": human_dimensions},
        "judge": {"overall_verdict": judge.get("overall_verdict"), "dimensions": judge_dimensions},
    }


def _verdict_from_lowest_applicable_score(record: dict) -> str | None:
    scores = [
        item.get("score")
        for item in record.get("dimensions", [])
        if item.get("applicable") is True and _is_int_score(item.get("score"))
    ]
    if not scores:
        return None
    if min(scores) == 1:
        return "fail"
    if min(scores) <= 3:
        return "partial"
    return "pass"


def _verdict_rule_consistency(records: list[dict], bootstrap_iterations: int, seed: int) -> dict | None:
    rubric = load_judge_rubric(config.JUDGE_RUBRIC_VERSION)
    rule = rubric["overall_verdict"].get("decision_rule")
    if rule != "lowest_applicable_score":
        return None
    stated = []
    derived = []
    for record in records:
        verdict = record.get("overall_verdict")
        expected = _verdict_from_lowest_applicable_score(record)
        if verdict in VERDICTS and expected in VERDICTS:
            stated.append(verdict)
            derived.append(expected)
    return {
        "decision_rule": rule,
        **_metric_summary(
            stated,
            derived,
            categories=VERDICTS,
            bootstrap_iterations=bootstrap_iterations,
            seed=seed,
        ),
    }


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
    example_results = [
        _example_result(example, labels_by_id[example["example_id"]], judge_by_id[example["example_id"]], position)
        for position, example in enumerate(judged)
        if judge_by_id.get(example["example_id"])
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
                "mean_absolute_difference": (
                    _mean([abs(human - judge) for human, judge in zip(score_human, score_judge)])
                    if score_human
                    else None
                ),
                "mean_signed_difference_judge_minus_human": (
                    _mean([judge - human for human, judge in zip(score_human, score_judge)])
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

    candidate_provenance = _candidate_provenance(examples)
    prompt_versions = candidate_provenance["prompt_versions"]
    candidate_prompt_version = next(iter(prompt_versions)) if len(prompt_versions) == 1 else "mixed"
    overall_metrics = _metric_summary(
        human_overall,
        judge_overall,
        categories=VERDICTS,
        bootstrap_iterations=bootstrap_iterations,
        seed=seed + 30,
    )
    human_rule_consistency = _verdict_rule_consistency(
        [labels_by_id[example["example_id"]] for example in judged],
        bootstrap_iterations,
        seed + 40,
    )
    judge_rule_consistency = _verdict_rule_consistency(
        [judge_by_id[example["example_id"]] for example in judged if judge_by_id.get(example["example_id"])],
        bootstrap_iterations,
        seed + 50,
    )
    if human_rule_consistency is not None:
        overall_metrics["verdict_rule_consistency"] = {
            "human": human_rule_consistency,
            "judge": judge_rule_consistency,
        }

    return {
        "created_at": utc_now(),
        "sample_id": sample_id,
        "label_sample_id": label_sample_id or sample_id,
        "prompt_version": candidate_prompt_version,
        "judge_model": config.JUDGE_MODEL,
        "judge_rubric_version": config.JUDGE_RUBRIC_VERSION,
        "candidate_provenance": candidate_provenance,
        "judge_runtime_provenance": {
            "configured_prompt_version": config.PROMPT_VERSION,
            "configured_assets": prompts.prompt_provenance(),
            "judge_rubric": judge_rubric_provenance(),
        },
        # Backward-compatible key. Candidate provenance above is authoritative
        # for the already-generated bot/user transcripts.
        "asset_provenance": prompts.prompt_provenance() | {"judge_rubric": judge_rubric_provenance()},
        "n_examples": len(examples),
        "n_labeled": len(labeled),
        "n_judged": len(judged),
        "judge_coverage_rate": len(judged) / len(labeled) if labeled else None,
        "judge_parse_rate": len(parse_ok) / len(judged) if judged else None,
        "overall_verdict": overall_metrics,
        "dimensions": dimensions,
        "annotation_drift": build_annotation_drift(example_results),
        "example_results": example_results,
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
        f"kappa={overall.get('kappa') if overall.get('kappa') is not None else 'n/a'} "
        f"pabak={overall.get('pabak') if overall.get('pabak') is not None else 'n/a'} "
        f"ac1={overall.get('gwet_ac1') if overall.get('gwet_ac1') is not None else 'n/a'}"
    )
    consistency = overall.get("verdict_rule_consistency")
    if consistency:
        print(
            "verdict_rule_consistency: "
            f"human={_format_pct(consistency['human'].get('agreement'))} "
            f"judge={_format_pct(consistency['judge'].get('agreement'))}"
        )
    for dimension, metrics in report["dimensions"].items():
        scores = metrics["scores"]
        binary = metrics["binary_met_unmet"]
        print(
            f"{dimension}: n={scores['n']} exact={_format_pct(scores.get('agreement'))} "
            f"within_one={_format_pct(scores.get('within_one_agreement'))} "
            f"weighted_kappa={scores.get('kappa') if scores.get('kappa') is not None else 'n/a'} "
            f"pabak={scores.get('pabak') if scores.get('pabak') is not None else 'n/a'} "
            f"ac1={scores.get('gwet_ac1') if scores.get('gwet_ac1') is not None else 'n/a'} "
            f"met_kappa={binary.get('kappa') if binary.get('kappa') is not None else 'n/a'}"
        )


def _before_after_metric(before: dict, after: dict, key: str) -> dict:
    before_value = before.get(key)
    after_value = after.get(key)
    return {
        "before": before_value,
        "after": after_value,
        "delta": _delta(before_value, after_value),
    }


def _mcnemar_exact_p(improved: int, regressed: int) -> float | None:
    discordant = improved + regressed
    if discordant == 0:
        return None
    tail = sum(math.comb(discordant, k) for k in range(min(improved, regressed) + 1)) / (2**discordant)
    return min(1.0, 2 * tail)


def _paired_correctness(before_correct: list[bool], after_correct: list[bool]) -> dict:
    if len(before_correct) != len(after_correct):
        raise ValueError("paired correctness lists must have equal length")
    improved = sum(not before and after for before, after in zip(before_correct, after_correct))
    regressed = sum(before and not after for before, after in zip(before_correct, after_correct))
    unchanged_correct = sum(before and after for before, after in zip(before_correct, after_correct))
    unchanged_wrong = sum(not before and not after for before, after in zip(before_correct, after_correct))
    n = len(before_correct)
    return {
        "n": n,
        "before_accuracy": _mean([int(value) for value in before_correct]),
        "after_accuracy": _mean([int(value) for value in after_correct]),
        "net_accuracy_delta": (improved - regressed) / n if n else None,
        "improved": improved,
        "regressed": regressed,
        "unchanged_correct": unchanged_correct,
        "unchanged_wrong": unchanged_wrong,
        "mcnemar_exact_p": _mcnemar_exact_p(improved, regressed),
    }


def _paired_report_comparison(before: dict, after: dict) -> dict:
    before_rows = {row["example_id"]: row for row in before.get("example_results", [])}
    after_rows = {row["example_id"]: row for row in after.get("example_results", [])}
    shared_ids = sorted(set(before_rows) & set(after_rows))
    if not shared_ids:
        return {"available": False, "reason": "reports do not contain shared example_results"}

    overall_before = []
    overall_after = []
    for example_id in shared_ids:
        b = before_rows[example_id]
        a = after_rows[example_id]
        overall_before.append(b["human"]["overall_verdict"] == b["judge"]["overall_verdict"])
        overall_after.append(a["human"]["overall_verdict"] == a["judge"]["overall_verdict"])

    dimensions = {}
    for dimension in JUDGE_DIMENSIONS:
        app_before = []
        app_after = []
        strict_before = []
        strict_after = []
        threshold_before = []
        threshold_after = []
        for example_id in shared_ids:
            b = before_rows[example_id]
            a = after_rows[example_id]
            bh = b["human"]["dimensions"][dimension]
            bj = b["judge"]["dimensions"][dimension]
            ah = a["human"]["dimensions"][dimension]
            aj = a["judge"]["dimensions"][dimension]

            # The same frozen labels should appear in both reports. If not,
            # exclude the row rather than silently treating it as paired.
            if bh != ah:
                continue
            app_before.append(bh["applicable"] == bj["applicable"])
            app_after.append(ah["applicable"] == aj["applicable"])

            def strict_correct(human: dict, judge: dict) -> bool:
                if human["applicable"] != judge["applicable"]:
                    return False
                if not human["applicable"]:
                    return True
                return human["score"] == judge["score"]

            def threshold_correct(human: dict, judge: dict) -> bool:
                if human["applicable"] != judge["applicable"]:
                    return False
                if not human["applicable"]:
                    return True
                if not _is_int_score(human.get("score")) or not _is_int_score(judge.get("score")):
                    return False
                return _binary_met(human["score"]) == _binary_met(judge["score"])

            strict_before.append(strict_correct(bh, bj))
            strict_after.append(strict_correct(ah, aj))
            threshold_before.append(threshold_correct(bh, bj))
            threshold_after.append(threshold_correct(ah, aj))
        dimensions[dimension] = {
            "applicability": _paired_correctness(app_before, app_after),
            "strict_applicability_and_exact_score": _paired_correctness(strict_before, strict_after),
            "applicability_and_met_unmet": _paired_correctness(threshold_before, threshold_after),
        }
    return {
        "available": True,
        "shared_example_ids": shared_ids,
        "overall_verdict": _paired_correctness(overall_before, overall_after),
        "dimensions": dimensions,
    }


def compare_reports(before_path: str, after_path: str) -> dict:
    before = read_json(before_path)
    after = read_json(after_path)
    dimensions = {}
    for dimension in sorted(set(before.get("dimensions", {})) | set(after.get("dimensions", {}))):
        before_dimension = before.get("dimensions", {}).get(dimension, {})
        after_dimension = after.get("dimensions", {}).get(dimension, {})
        dimensions[dimension] = {}
        for family in ("applicability", "scores", "binary_met_unmet"):
            before_metrics = before_dimension.get(family, {})
            after_metrics = after_dimension.get(family, {})
            dimensions[dimension][family] = {
                key: _before_after_metric(before_metrics, after_metrics, key)
                for key in (
                    "n",
                    "agreement",
                    "kappa",
                    "pabak",
                    "gwet_ac1",
                    "within_one_agreement",
                    "mean_absolute_difference",
                    "mean_signed_difference_judge_minus_human",
                )
                if key in before_metrics or key in after_metrics
            }
    before_overall = before.get("overall_verdict", {})
    after_overall = after.get("overall_verdict", {})
    return {
        "created_at": utc_now(),
        "before": before_path,
        "after": after_path,
        "overall_verdict": {
            key: _before_after_metric(before_overall, after_overall, key)
            for key in ("n", "agreement", "kappa", "pabak", "gwet_ac1")
        },
        "dimensions": dimensions,
        "paired": _paired_report_comparison(before, after),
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
    judge_source = parser.add_mutually_exclusive_group()
    judge_source.add_argument("--rescore-judge", action="store_true", help="run the current judge over frozen transcripts")
    judge_source.add_argument(
        "--judge-outputs",
        default=None,
        help="reuse a saved *-rescored-judge.json sidecar without API calls",
    )
    parser.add_argument(
        "--judge-outputs-out",
        default=None,
        help="explicit path for newly rescored raw judge outputs; useful while human labels are still pending",
    )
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
    if args.judge_outputs:
        try:
            rescored = load_judge_outputs(
                args.judge_outputs,
                expected_rubric=config.JUDGE_RUBRIC_VERSION,
                expected_model=config.JUDGE_MODEL,
            )
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
    if args.judge_outputs_out and not args.rescore_judge:
        raise SystemExit("--judge-outputs-out requires --rescore-judge")
    if args.rescore_judge and rescored is not None and (args.out or args.judge_outputs_out):
        # Persist the raw rescored judge outputs beside the report: they cost API calls
        # to produce and cannot be regenerated after provider access ends.
        sidecar = (
            Path(args.judge_outputs_out)
            if args.judge_outputs_out
            else Path(args.out).with_name(Path(args.out).stem + "-rescored-judge.json")
        )
        write_json(
            {
                "created_at": utc_now(),
                "sample_id": args.sample_id,
                "judge_model": config.JUDGE_MODEL,
                "judge_rubric_version": config.JUDGE_RUBRIC_VERSION,
                "candidate_provenance": _candidate_provenance(examples),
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
