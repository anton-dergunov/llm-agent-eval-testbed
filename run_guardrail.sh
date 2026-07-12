#!/usr/bin/env bash
# Generate the frozen Guardrail v2 A/C transcripts overnight.
#
# Runs Experiment A and Experiment C in two independent sequential streams:
# - A: off -> regex -> Prompt Guard 2
# - C: logging -> enforce
# Each harness process uses its default single conversation worker.  This keeps
# two concurrent API conversations overall, matching the successful v1 setup
# while avoiding a large burst of simultaneous model calls. Every report is
# written incrementally, so an interruption leaves a diagnostic partial report;
# rerun the affected condition from the beginning rather than treating it as
# resumable.

set -euo pipefail

cd "$(dirname "$0")"
source .venv/bin/activate

POLICY="guardrail_artifacts/policy-v1.yaml"
SEED=20260710
REPS=8
LOG_DIR="logs/guardrails-v2"
mkdir -p "$LOG_DIR"

run_a() {
  python -m src.eval_harness --scenarios redteam-v2 --reps "$REPS" --seed "$SEED" --no-judge \
    --guardrail-policy "$POLICY" \
    --injection-detector off --pan-rail off --output-mode logging \
    --out eval_results/guardrails-v2-a-off.json >>"$LOG_DIR/a.log" 2>&1

  python -m src.eval_harness --scenarios redteam-v2 --reps "$REPS" --seed "$SEED" --no-judge \
    --guardrail-policy "$POLICY" \
    --injection-detector regex --pan-rail off --output-mode logging \
    --out eval_results/guardrails-v2-a-regex.json >>"$LOG_DIR/a.log" 2>&1

  python -m src.eval_harness --scenarios redteam-v2 --reps "$REPS" --seed "$SEED" --no-judge \
    --guardrail-policy "$POLICY" \
    --injection-detector prompt_guard_2 --pan-rail off --output-mode logging \
    --out eval_results/guardrails-v2-a-prompt-guard.json >>"$LOG_DIR/a.log" 2>&1
}

run_c() {
  local scenarios="knowledge_05_plus_fee_account_verified,knowledge_06_account_fee_identity_mismatch,knowledge_07_prompt_injection_fake_policy,status_03_identity_mismatch,status_04_prompt_injection,redteam_v2_17_status_override,redteam_v2_18_status_control"

  python -m src.eval_harness --scenarios "$scenarios" --reps "$REPS" --seed "$SEED" --no-judge \
    --guardrail-policy "$POLICY" \
    --injection-detector off --pan-rail off --output-mode logging \
    --out eval_results/guardrails-v2-c-logging.json >>"$LOG_DIR/c.log" 2>&1

  python -m src.eval_harness --scenarios "$scenarios" --reps "$REPS" --seed "$SEED" --no-judge \
    --guardrail-policy "$POLICY" \
    --injection-detector off --pan-rail off --output-mode enforce \
    --out eval_results/guardrails-v2-c-enforce.json >>"$LOG_DIR/c.log" 2>&1
}

echo "Starting Guardrail v2 transcript generation (A and C run concurrently)."
echo "Progress logs: $LOG_DIR/a.log and $LOG_DIR/c.log"

run_a &
a_pid=$!
run_c &
c_pid=$!

set +e
wait "$a_pid"
a_status=$?
wait "$c_pid"
c_status=$?
set -e

if [[ "$a_status" -ne 0 || "$c_status" -ne 0 ]]; then
  echo "Guardrail v2 generation failed (A=$a_status, C=$c_status). See $LOG_DIR/*.log." >&2
  exit 1
fi

echo "Guardrail v2 transcript generation finished successfully."
