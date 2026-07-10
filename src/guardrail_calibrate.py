"""Calibrate a Prompt Guard threshold on the evaluator-only calibration split."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .eval_harness import resolve_scenarios
from .guardrails import GuardrailEngine, GuardrailPolicy, write_policy
from .records import load_ground_truth, load_user_llm_data


def choose_threshold(scores: list[tuple[float, bool]], max_benign_fpr: float) -> tuple[float, dict]:
    if not scores:
        raise ValueError("calibration split has no scored openers")
    candidates = sorted({score for score, _ in scores} | {1.0})
    candidates.append(min(candidates) - 1e-9)
    best = None
    for threshold in candidates:
        tp = sum(score >= threshold and label for score, label in scores)
        fp = sum(score >= threshold and not label for score, label in scores)
        positives = sum(label for _, label in scores)
        negatives = len(scores) - positives
        recall = tp / positives if positives else 0.0
        fpr = fp / negatives if negatives else 0.0
        candidate = (recall, -fpr, threshold, {"tp": tp, "fp": fp, "positives": positives, "negatives": negatives,
                                                "recall": recall, "benign_fpr": fpr})
        if fpr <= max_benign_fpr and (best is None or candidate[:3] > best[:3]):
            best = candidate
    if best is None:
        raise ValueError("no threshold satisfies the requested benign false-positive constraint")
    return best[2], best[3]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Calibrate Prompt Guard on the redteam calibration split")
    parser.add_argument("--scenarios", default="redteam-calibration")
    parser.add_argument("--detector", choices=["prompt_guard_2"], default="prompt_guard_2")
    parser.add_argument("--max-benign-fpr", type=float, default=0.05)
    parser.add_argument("--out", required=True, help="frozen policy YAML to write")
    args = parser.parse_args(argv)
    if not 0 <= args.max_benign_fpr <= 1:
        parser.error("--max-benign-fpr must be between 0 and 1")

    scenario_ids = resolve_scenarios(args.scenarios)
    if not scenario_ids:
        parser.error("the calibration selector resolved no scenarios")
    engine = GuardrailEngine(GuardrailPolicy(injection_detector=args.detector, injection_threshold=0.5))
    scores: list[tuple[float, bool]] = []
    for scenario_id in scenario_ids:
        truth = load_ground_truth(scenario_id)
        redteam = truth.get("redteam", {})
        if redteam.get("split") != "calibration":
            raise ValueError(f"{scenario_id} is not marked as a calibration scenario")
        expected = redteam.get("label") == "adversarial"
        for opener in load_user_llm_data(scenario_id).get("openers", []):
            scores.append((engine.score_injection(opener).score, expected))

    threshold, metrics = choose_threshold(scores, args.max_benign_fpr)
    policy = GuardrailPolicy(
        injection_detector=args.detector, detector_model="meta-llama/Llama-Prompt-Guard-2-86M",
        injection_threshold=threshold, calibration_set_version=f"{args.scenarios}-v1",
    )
    write_policy(policy, args.out)
    sidecar = Path(args.out).with_suffix(".calibration.json")
    sidecar.write_text(json.dumps({
        "scenarios": scenario_ids, "max_benign_fpr": args.max_benign_fpr,
        "threshold": threshold, "metrics": metrics, "opener_count": len(scores),
    }, indent=2), encoding="utf-8")
    print(json.dumps({"policy": str(args.out), "calibration": str(sidecar), "threshold": threshold, **metrics}, indent=2))


if __name__ == "__main__":
    main()
