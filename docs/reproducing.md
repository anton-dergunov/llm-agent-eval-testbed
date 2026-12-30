# Reproducing the results

The saved reports are part of the repository, so most tables can be rebuilt offline and for free. New
conversations need an API key and cost money.

## Setup

Python 3.11 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Two optional extras: `requirements-guardrails.txt` for the Prompt Guard 2 detector (installs PyTorch), and
`requirements-labeling.txt` for the labelling app.

## Without an API key

**Tests.** They use a fake LLM and no network.

```bash
PYTHONPATH=. pytest -q
```

**Corrected tables** for the prompt, temperature, time and guardrail experiments. This rewrites
[recomputed-tables.md](experiments/recomputed-tables.md) and takes a few seconds.

```bash
python scripts/reanalyze_saved_results.py
```

**Judge calibration** from the saved labels and saved judge replies. The rubric version must name the rubric
that produced the replies.

```bash
mkdir -p out

# Pilot, 20 labels, rubric V1
MERIDIAN_JUDGE_RUBRIC_VERSION=judge-rubric-v1 python scripts/calibrate_judge.py \
  --reports eval_results/judge-candidates-v1.json \
  --labels calibration/judge_gold-pilot-v1.jsonl --sample-id judge-pilot-v1 \
  --out out/pilot.json

# 80 labels, rubric V2 (for V3, replace v2judge by v3judge and rubric-v2 by rubric-v3)
MERIDIAN_JUDGE_RUBRIC_VERSION=judge-rubric-v2 python scripts/calibrate_judge.py \
  --reports eval_results/judge-candidates-v1.json --sample-id judge-gold-v2 \
  --judge-outputs calibration/reports/judge-gold-v2-v2judge-rescored-judge.json \
  --out out/v2.json

# 30 fresh labels, rubric V4
MERIDIAN_JUDGE_RUBRIC_VERSION=judge-rubric-v4 python scripts/calibrate_judge.py \
  --reports eval_results/judge-candidates-v1.json \
  --labels calibration/judge_gold-v4-validation.jsonl --sample-id judge-gold-v4-validation \
  --judge-outputs calibration/reports/judge-gold-v4-validation-v4judge-rescored-judge.json \
  --out out/v4.json

# The same person labelling 10 conversations twice
python scripts/compare_judge_retest.py \
  --official-labels calibration/judge_gold.jsonl --official-sample-id judge-gold-v2 \
  --retest-labels calibration/judge_gold-v2-retest.jsonl --retest-sample-id judge-gold-v2-retest \
  --retest-manifest calibration/samples/judge-gold-v2-retest.json --out out/retest.json
```

Adding `--rescore-judge` calls the judge model again and costs money.

**Guardrail comparison** from the saved reports:

```bash
python -m src.guardrail_report --reports eval_results/guardrails-v2-a-*.json
python -m src.guardrail_report --reports eval_results/guardrails-v2-c-*.json
```

## With an API key

Copy `.env.example` to `.env` and add the key. Start small:

```bash
python -m src.eval_harness --scenarios freeze --reps 1 --no-judge
```

The guardrail commands are in [guardrails-results.md](experiments/guardrails-results.md).

> **Careful with the two experiment runners.** `python -m src.optimization` and
> `python -m src.optimization_time` start paid runs at once, and without an argument they run the whole
> experiment. They write into `eval_results/` and move saved reports aside when the settings no longer match.
> Work on a copy of the repository.

New runs will not repeat the saved ones exactly. The models are sampled, providers update them, and the seed
is only a request to the provider.

## Where things are

| Path | Contents |
|---|---|
| [`eval_results/`](../eval_results) | Final reports with transcripts, checks and judge replies |
| [`calibration/`](../calibration) | Human labels, sample lists, saved judge replies and calibration reports |
| [`adjudications/`](../adjudications) | Decisions about single alerts and claims |
| [`experiments/`](../experiments), [`prompts/`](../prompts), [`rubrics/`](../rubrics) | Frozen settings, prompts and rubrics. Reports refer to them by hash. |
| [`provenance/`](../provenance) | What is known about the earliest runs |
| [`guardrail_artifacts/`](../guardrail_artifacts) | The frozen detector threshold and its calibration |

`calibration/judge_gold.jsonl` and `judge_gold-official-20260713.jsonl` have the same content. The second is
the snapshot used for the official results, and the labelling app does not write to it by default. The same holds for the
two `v4-validation` files.

Raw request logs are not published. The reports contain the full transcripts.

The runners' own help text mentions `run_opt_exp.sh`. That wrapper no longer exists; use the `python -m`
commands.
