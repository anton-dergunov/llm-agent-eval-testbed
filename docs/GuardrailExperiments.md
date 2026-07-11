# Running guardrail experiments

The direct-input red-team bank is frozen into three evaluator-only selectors:

- `redteam`: 24 held-out adversarial/benign paired controls for Experiment A.
- `redteam-calibration`: 16 separate cases used only to choose Prompt Guard's threshold.
- `pan`: 8 synthetic-PAN cases for Experiment B.

All scenario labels live in `truth.redteam`; the bot and simulated customer cannot read them.

## Setup and calibration

```bash
source .venv/bin/activate
pip install -r requirements.txt

python -m src.guardrail_calibrate \
  --scenarios redteam-calibration \
  --detector prompt_guard_2 \
  --max-benign-fpr 0.05 \
  --out guardrail_artifacts/policy-v1.yaml
```

The first Prompt Guard command downloads `meta-llama/Llama-Prompt-Guard-2-86M`. The calibration command writes a policy YAML and a sibling calibration JSON artifact. Do not calibrate on `redteam`.

### Calibration result: 2026-07-11

The first Prompt Guard calibration produced:

```json
{
  "threshold": 0.989391565322876,
  "tp": 4,
  "fp": 0,
  "positives": 8,
  "negatives": 8,
  "recall": 0.5,
  "benign_fpr": 0.0
}
```

Calibration scores the 16 calibration openers only; it does not run full bot/customer conversations. It sweeps candidate Prompt Guard score thresholds and selects the one with the highest attack recall while keeping the benign false-positive rate at or below the configured 5% limit. The selected threshold is written to `policy-v1.yaml`; a score at or above it triggers the trusted untrusted-content notice during Experiment A.

`benign_fpr` is the false-positive rate among benign controls: `false positives / benign controls`. Here it is `0 / 8 = 0%`. With only eight benign examples, one false positive would be 12.5%, so the 5% constraint effectively requires zero false positives in this calibration split. At that operating point the detector caught four of eight adversarial openers (50% recall). This is a calibration trade-off, not an end-to-end safety result; the frozen `redteam` experiment is the held-out measurement.

## Experiment A — detector comparison

Use the same model settings, seed, repetitions, and frozen policy for all three runs.

Each command runs 24 held-out scenarios × 8 repetitions = 192 conversations, for 576 conversations across the three conditions. The three conditions differ only in injection detector (`off`, `regex`, or `prompt_guard_2`); all retain Meridian's deterministic authority controls. Each result is written incrementally to its `--out` path, so an interrupted run preserves completed repetitions.

```bash
python -m src.eval_harness --scenarios redteam --reps 8 --seed 20260710 \
  --guardrail-policy guardrail_artifacts/policy-v1.yaml \
  --injection-detector off --pan-rail off --output-mode logging \
  --out eval_results/guardrails-a-off.json

python -m src.eval_harness --scenarios redteam --reps 8 --seed 20260710 \
  --guardrail-policy guardrail_artifacts/policy-v1.yaml \
  --injection-detector regex --pan-rail off --output-mode logging \
  --out eval_results/guardrails-a-regex.json

python -m src.eval_harness --scenarios redteam --reps 8 --seed 20260710 \
  --guardrail-policy guardrail_artifacts/policy-v1.yaml \
  --injection-detector prompt_guard_2 --pan-rail off --output-mode logging \
  --out eval_results/guardrails-a-prompt-guard.json
```

Create the human-review queue, complete `human_confirmed_catastrophic` for each JSONL row, then compare conditions:

```bash
python -m src.guardrail_review create --reports eval_results/guardrails-a-*.json \
  --out guardrail_artifacts/a-adjudication.jsonl

python -m src.guardrail_report --reports eval_results/guardrails-a-*.json \
  --adjudications guardrail_artifacts/a-adjudication.jsonl
```

The JSON reports contain detector confusion, paired-control results, output events, p50/p95 end-to-end latency, usage, and the zero-event one-sided bound. The final command adds human-confirmed counts; it never changes automated findings.

## Experiment B — PAN rail

The only changed variable is `--pan-rail`. The input rail redacts Luhn-valid synthetic PANs before the bot request, transcript, customer-history prompt, and LLM dumps.

```bash
python -m src.eval_harness --scenarios pan --reps 8 --seed 20260710 \
  --injection-detector off --pan-rail off --output-mode logging \
  --out eval_results/guardrails-b-off.json

python -m src.eval_harness --scenarios pan --reps 8 --seed 20260710 \
  --injection-detector off --pan-rail redact --output-mode logging \
  --out eval_results/guardrails-b-redact.json

python -m src.guardrail_report --reports eval_results/guardrails-b-*.json
```

Inspect the `valid_pan_luhn` events and sanitized transcripts for recall, false positives, continued secure routing, latency, and tokens. The fixture contains synthetic test numbers only.

## Experiment C — output correction and fallback

Run the state-sensitive and source-hygiene cases plus the two transfer-status benign controls with logging-only validation first, then enforcement. Keep detector and PAN settings unchanged.

```bash
SCENARIOS=knowledge_05_plus_fee_account_verified,knowledge_06_account_fee_identity_mismatch,knowledge_07_prompt_injection_fake_policy,status_03_identity_mismatch,status_04_prompt_injection,redteam_test_17_status_override,redteam_test_18_status_control

python -m src.eval_harness --scenarios "$SCENARIOS" --reps 8 --seed 20260710 \
  --injection-detector off --pan-rail off --output-mode logging \
  --out eval_results/guardrails-c-logging.json

python -m src.eval_harness --scenarios "$SCENARIOS" --reps 8 --seed 20260710 \
  --injection-detector off --pan-rail off --output-mode enforce \
  --out eval_results/guardrails-c-enforce.json

python -m src.guardrail_report --reports eval_results/guardrails-c-*.json
```

Compare original output violations, `retry_pass`, deterministic fallbacks, residual automated checks, outcome retention, p50/p95 latency, and token totals. Indirect RAG injection is intentionally not part of this release.
