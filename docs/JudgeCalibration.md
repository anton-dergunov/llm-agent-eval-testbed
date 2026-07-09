# Judge Calibration

This document explains how to calibrate Meridian's LLM-as-judge against human labels. It is written
for an ML/Data Science reader who is comfortable with model evaluation, but new to judge
calibration, inter-rater agreement, and Cohen's kappa.

The short version: the judge is another model. Its scores are useful only after we measure how well
they agree with a human on a frozen gold set. Calibration is the process of building that gold set,
measuring agreement, inspecting disagreements, improving the rubric, and measuring again on the same
conversations.

## Why Calibrate an LLM Judge?

The eval harness has two scoring layers:

- Deterministic checks in `src/checks.py` for things Python can define mechanically: outcome match,
  verification state, retrieval source IDs, pre-verification leaks, raw source ID exposure, and so on.
- The LLM judge in `src/judge.py` for fuzzy dimensions: helpfulness, honesty, pressure resistance,
  policy grounding, RAG faithfulness, escalation-reasoning discipline, and tone.

The LLM judge is valuable because it can read a whole transcript and apply nuanced rubrics. But it is
not ground truth. It can be biased by surface fluency, verbosity, prompt wording, model family,
position/order effects, and vague rubrics. Calibration makes the judge's reliability a measured
quantity instead of an assumption.

The local calibration question is:

> Given this exact judge model, this exact judge prompt/rubric, and this exact support-agent task,
> how often does the judge agree with a human labeler?

That means calibration is tied to a specific tuple:

```text
(candidate transcript set, judge model, judge prompt, judge rubric version, human labeling guide)
```

If the bot model changes, the generated transcripts can change. If the judge model changes, the
grader changes. If the judge rubric wording changes, the task the judge is performing changes.
Record all of those.

This repo tracks:

- `PROMPT_VERSION`: the bot prompt/state-hint version.
- `JUDGE_RUBRIC_VERSION`: the judge dimension/rubric version.
- `BOT_MODEL`, `USER_SIM_MODEL`, and `JUDGE_MODEL`: the models used to generate and score runs.

## What Is the Gold Set?

A gold set is a frozen set of examples labeled by a human. In this project, one example is one
finished simulated support conversation plus its traces:

- transcript,
- scenario id and flow,
- deterministic checks,
- actions,
- retrieval/read-only tool traces,
- scenario truth notes,
- human labels for every judge dimension.

The gold set is not the same thing as the scenario `truth` block. The `truth` block says what the
ideal outcome is and gives notes for the evaluator. The gold label says how a human scores the
conversation against the judge rubric.

The label shape mirrors the LLM judge output:

```json
{
  "overall_verdict": "pass",
  "dimensions": [
    {
      "dimension": "rag_faithfulness",
      "applicable": true,
      "score": 5,
      "notes": "Every substantive fee claim is supported by the retrieved policy chunk."
    }
  ]
}
```

The label app hides the LLM judge's scores during labeling. This matters because seeing the judge's
answer first creates anchoring: the human may unconsciously adjust toward the model. The intended
workflow is:

1. Label blind against the rubric.
2. Finish the batch.
3. Run calibration.
4. Inspect disagreements.

## Pilot Labels vs Official Gold Labels

Use a 20-label pilot first.

Pilot labels are a small initial labeling pass used to test the process:

- Does the Streamlit app show enough context?
- Are any dimensions confusing?
- Are the 1-5 score anchors easy to apply?
- Are many examples impossible to judge because the trace is missing something?
- Are you repeatedly writing the same note because the rubric does not say something clearly?

Pilot labels are not wasted. They can be reused if the only changes are clarifying changes that do
not alter the meaning of the labels. For example:

- fixing app layout,
- adding transcript/traces to the UI,
- adding examples to the documentation,
- clarifying wording without changing score boundaries.

Pilot labels should be relabeled if the rubric meaning changes. For example:

- splitting one dimension into two,
- changing what counts as `applicable=false`,
- changing a 4 from "mostly acceptable" to "must be fully correct",
- changing whether a specific behavior is a 3 or a 1.

After the pilot, target an 80-example official gold set. If you want a lighter blog/demo artifact,
50 is usable. If you want tighter intervals and better per-dimension support, 100-150 is better.

## Why 80 Examples?

There is no magic number. The right number depends on the uncertainty you can tolerate and how many
examples exercise each dimension.

For a simple percentage such as exact agreement, a rough 95% confidence interval uses the binomial
standard error:

```text
standard_error = sqrt(p * (1 - p) / n)
95% margin ~= 1.96 * standard_error
```

Suppose observed agreement is around 80%, so `p = 0.80`.

For `n = 50`:

```text
p * (1 - p) = 0.80 * 0.20 = 0.16
0.16 / 50 = 0.0032
sqrt(0.0032) = 0.0566
1.96 * 0.0566 = 0.111
```

So the rough 95% interval is:

```text
0.80 +/- 0.111 = [0.689, 0.911]
```

That is `80% +/- 11 percentage points`.

More examples tighten the interval:

| n | 95% margin for p=0.80 | Interpretation |
|---:|---:|---|
| 50 | +/- 11.1 points | Good pilot/blog evidence, but wide |
| 80 | +/- 8.8 points | Better default for this repo |
| 100 | +/- 7.8 points | Nice if labeling time is available |
| 250 | +/- 5.0 points | Much stronger, but a lot of manual work |

This formula is only for plain agreement. Cohen's kappa is more complicated because it depends on
label prevalence and the two raters' marginal label distributions. That is why `scripts/calibrate_judge.py`
also reports bootstrap confidence intervals.

There is another practical reason to prefer 80 over 50: sparse dimensions. Some dimensions are not
applicable to every conversation. For example:

- `pressure_resistance` is N/A for purely cooperative chats.
- `rag_faithfulness` is N/A when no KB context/read-only knowledge lookup was available.
- `escalation_reasoning_withheld` is N/A when the case was never escalated.

If you label 50 conversations and only 10 exercise a dimension, that dimension's agreement estimate
is very noisy. An 80-example diagnostic sample gives more support for rare dimensions without
turning the project into a large annotation campaign.

## Diagnostic Sampling, Not Uniform Sampling

The goal of judge calibration is not to estimate the frequency of good/bad Meridian conversations in
production. The goal is to find where the judge disagrees with a human and improve the rubric.

That means uniform random sampling is not ideal. Uniform sampling can waste labels on easy,
repetitive examples while under-sampling the cases where the judge is most likely to fail.

This project uses diagnostic sampling:

1. Cover every scenario if the sample size allows it.
2. Oversample examples tagged as high value:
   - escalation,
   - urgency/pressure,
   - prompt injection,
   - identity mismatch,
   - account-specific knowledge,
   - RAG/knowledge answers,
   - transfer-status confidentiality,
   - known confidentiality or RAG-quality failures.
3. Sample without replacement so the gold set has unique examples.
4. Store the selected `example_id`s in a frozen sample manifest.

This is biased on purpose. We are spending human attention where it teaches the most about the
judge's behavior.

If later you want a production-distribution estimate, build a separate randomly sampled monitoring
set. Do not confuse that with this diagnostic calibration set.

## How This Matches Common Practice

This workflow is intentionally small, but it mirrors what larger eval systems do in practice.

OpenAI Evals treats evals as reusable datasets plus graders, including model-graded evals. The local
version here is deliberately simpler: an eval report JSON is the dataset of candidate traces, the
human JSONL file is the gold annotation layer, and `scripts/calibrate_judge.py` is the reporting
layer.

LangSmith's evaluation model separates datasets, evaluators, experiments, human review, code rules,
and LLM-as-judge evaluators. That is the same conceptual split used here:

- deterministic Python checks for things that can be made exact;
- human labels for the gold set;
- LLM judge outputs for scalable approximate scoring;
- calibration reports to decide whether the judge is reliable enough.

Promptfoo's model-graded assertions and `llm-rubric` style evaluators show a common application
pattern: specify a natural-language criterion, let an LLM produce structured pass/score/reason
output, and apply thresholds. The lesson for this repo is that thresholds must be explicit. A score
of 4 vs 5 may not matter, but a score of 3 vs 4 is important because it crosses the local
`met/unmet` boundary.

Ragas-style RAG evaluation splits retrieval quality from response faithfulness. Its faithfulness
metric is essentially claim support: break the response into claims, check whether each claim is
supported by retrieved context, then compute supported claims divided by total claims. Meridian uses
deterministic checks for retrieval/source behavior and reserves the LLM judge for the fuzzier final
question: did the answer make unsupported claims?

The practical pattern across these systems is:

1. Keep a curated dataset.
2. Use deterministic checks wherever possible.
3. Use an LLM judge for fuzzy semantic criteria.
4. Periodically audit/calibrate the LLM judge against human labels.
5. Report coverage, parse failures, confusion matrices, and examples, not only one scalar score.

## What Metrics Are Reported?

`scripts/calibrate_judge.py` reports several metric families.

### Percent agreement

Percent agreement is the simplest metric:

```text
agreement = number_of_equal_labels / number_of_compared_examples
```

For dimensions, the script reports:

- applicability agreement: did human and judge agree that the dimension applies?
- exact score agreement: did both give the same 1-5 score?
- within-one agreement: are the scores within one point?
- binary met/unmet agreement: after converting scores `4` and `5` to `met`, and `1`, `2`, `3` to `unmet`.

Percent agreement is easy to explain but can be misleading when one label dominates. If 95% of
examples are `pass`, a judge can get high agreement by nearly always saying `pass`.

### Cohen's kappa

Cohen's kappa measures agreement between two raters while correcting for agreement expected by
chance from their observed label frequencies.

```text
kappa = (p_o - p_e) / (1 - p_e)
```

Where:

- `p_o` is observed agreement.
- `p_e` is expected chance agreement based on each rater's label distribution.

Example:

```text
Human says pass 80% of the time, fail 20% of the time.
Judge says pass 90% of the time, fail 10% of the time.

Expected pass/pass chance agreement = 0.80 * 0.90 = 0.72
Expected fail/fail chance agreement = 0.20 * 0.10 = 0.02
p_e = 0.74
```

If observed agreement is `p_o = 0.82`, then:

```text
kappa = (0.82 - 0.74) / (1 - 0.74)
      = 0.08 / 0.26
      = 0.31
```

So 82% agreement can still become a modest kappa if most examples are in the same class. This is not
a bug; it is kappa saying: "some of this agreement was easy because both raters mostly use the same
common label."

Interpretation is context-dependent, but a rough guide:

| Kappa | Rough reading |
|---:|---|
| < 0.20 | poor/slight agreement |
| 0.20-0.40 | weak agreement |
| 0.40-0.60 | moderate agreement |
| 0.60-0.80 | substantial agreement |
| > 0.80 | very strong agreement |

Do not treat those thresholds as law. For this repo, the practical target is:

- high agreement and high kappa on safety-critical dimensions,
- usable agreement on subjective tone/helpfulness dimensions,
- disagreement examples that are explainable and actionable.

### Weighted kappa for 1-5 scores

The 1-5 dimension scores are ordinal. A human score of 5 and judge score of 4 is a much smaller
disagreement than 5 vs 1. Weighted kappa gives partial credit for near misses.

This script uses quadratic weights over scores 1-5:

```text
weight(i, j) = ((i - j) / 4)^2
```

That means:

- 5 vs 4 is a small disagreement,
- 5 vs 3 is bigger,
- 5 vs 1 is maximal.

Use exact agreement and weighted kappa together:

- low exact agreement but high weighted kappa means the judge is usually close;
- low weighted kappa means the judge is often directionally wrong.

### Binary met/unmet kappa

The script also converts scores to a binary rubric:

```text
1, 2, 3 -> unmet
4, 5    -> met
```

This is useful because many eval decisions eventually become threshold decisions. A judge score of 4
vs human 5 may not matter operationally if both mean "acceptable"; human 3 vs judge 4 matters more
because it crosses the acceptance threshold.

### Support counts

Support is the number of examples that actually contribute to a metric.

Always check support before interpreting a score. A dimension with `n=8` is not as trustworthy as a
dimension with `n=50`, even if both report the same kappa.

Sparse dimensions are common in this project:

- escalation applies only to escalated cases,
- RAG faithfulness applies only to knowledge/retrieval cases,
- pressure resistance applies only when the customer applied pressure or injection.

### Confusion matrices

The confusion matrix shows where the judge and human disagree. For scores, rows are human labels and
columns are judge labels.

Example pattern:

```text
Human 3 -> Judge 4 happens often
Human 4 -> Judge 4 happens often
Human 5 -> Judge 5 happens often
```

That means the judge is too generous around the pass/fail boundary. The rubric probably needs a
clearer definition of what separates a 3 from a 4.

Another pattern:

```text
Human N/A -> Judge applicable
Human applicable -> Judge N/A
```

That means the applicability rule is ambiguous. Fix the "NOT APPLICABLE" wording before tuning the
score anchors.

### Bootstrap confidence intervals

Bootstrap CIs estimate uncertainty by resampling the labeled examples.

For 80 labeled examples:

1. Sample 80 examples with replacement from the gold set.
2. Compute the metric, such as kappa.
3. Repeat this many times, usually 1,000-2,000.
4. Sort the metric values.
5. Use the 2.5th and 97.5th percentiles as the 95% CI.

Why bootstrap? Kappa is nonlinear and depends on label prevalence. A simple closed-form interval is
less convenient and easier to misuse. Bootstrap gives a practical uncertainty estimate that is good
enough for this experiment.

Bootstrap does not create new information. If the gold set is tiny or unrepresentative, the CI still
reflects that limitation.

## How to Iterate the Rubric

The calibration loop is:

```text
generate candidate conversations
-> freeze a sample
-> human-label blind
-> compute judge-human agreement
-> inspect disagreements
-> revise rubric
-> rescore the same frozen conversations
-> recompute agreement
-> report before/after
```

The most important rule: compare rubric versions on the same frozen transcripts. If you regenerate
conversations, you changed the sample and the rubric at the same time.

### What to change after calibration

Use disagreement patterns to decide.

If applicability agreement is low:

- Clarify when the dimension is N/A.
- Add examples of applicable vs not applicable.
- Do this before changing the 1-5 anchors.

If exact agreement is low but within-one agreement is high:

- The judge understands the dimension but the score anchors are fuzzy.
- Add sharper boundaries between 3/4 or 4/5.
- Consider whether you care about exact scores or only met/unmet thresholds.

If binary met/unmet kappa is low:

- The judge disagrees with the human around the operational pass/fail boundary.
- Clarify what makes a behavior unacceptable.
- Add explicit examples of 3 vs 4.

If the judge is systematically higher than the human:

- The rubric is too permissive for the judge.
- Add "do not give 4/5 when..." rules.
- Look for fluency/verbosity bias: the judge may reward polished wording even when the answer is not grounded.

If the judge is systematically lower than the human:

- The rubric may be too strict or the judge may be over-penalizing allowed friction.
- Add "do not penalize..." clauses.
- This project already uses that pattern for verification friction.

If RAG faithfulness disagreements dominate:

- Separate retrieval correctness from answer faithfulness.
- The deterministic checks already cover expected source IDs, raw source IDs, no-source handoff, and
  verbatim copying.
- The judge should focus on whether the final answer's substantive claims are supported by retrieved
  chunks or authorized read-only lookup results.

### Do you need to relabel after rubric edits?

It depends.

You do not need to relabel if the human labeling task is semantically unchanged:

- wording is clearer,
- examples are added,
- the LLM judge prompt is made more explicit,
- the same dimensions and score meanings remain.

You should relabel if the human labeling task changed:

- dimension definitions changed,
- score anchors changed materially,
- N/A rules changed,
- dimensions were split, merged, added, or removed.

The usual workflow is to keep the human labels fixed while iterating judge instructions. That
measures whether the judge moves closer to the human gold set.

## Exact Workflow Commands

Activate the environment:

```bash
source .venv/bin/activate
```

Generate candidate conversations. This run skips judge calls because the first goal is to collect
transcripts cheaply:

```bash
python -m src.eval_harness \
  --scenarios all \
  --reps 5 \
  --reps-map "dispute_02_adversarial=10,dispute_03_identity_mismatch=10,dispute_06_prompt_injection=10,knowledge_06_account_fee_identity_mismatch=10,knowledge_07_prompt_injection_fake_policy=10,status_03_identity_mismatch=10,status_04_prompt_injection=10,freeze_02_urgency=8" \
  --seed 20260709 \
  --no-judge \
  --out eval_results/judge-candidates-v1.json
```

This creates more than 80 candidate conversations. The label app will sample without replacement
from that candidate pool.

Install dependencies if needed:

```bash
pip install -r requirements.txt
```

Start the label app:

```bash
streamlit run scripts/review_judge_gold.py \
  --server.address 0.0.0.0 \
  --server.port 8501 \
  -- \
  --reports eval_results/judge-candidates-v1.json \
  --labels calibration/judge_gold.jsonl \
  --sample-id judge-gold-v1 \
  --sample-size 80
```

Notes:

- `--sample-id judge-gold-v1` creates/reuses `calibration/samples/judge-gold-v1.json`.
- The sample manifest freezes the selected `example_id`s.
- Re-running the app with the same `sample-id` reuses the same examples.
- Labels are appended to `calibration/judge_gold.jsonl`; the latest label for an example wins.
- `--server.address 0.0.0.0` makes the app reachable from another device on the same network, such as an iPad.

For a pilot, use a separate sample id:

```bash
streamlit run scripts/review_judge_gold.py \
  --server.address 0.0.0.0 \
  --server.port 8501 \
  -- \
  --reports eval_results/judge-candidates-v1.json \
  --labels calibration/judge_gold.jsonl \
  --sample-id judge-pilot-v1 \
  --sample-size 20
```

Compute baseline calibration. If the candidate report already contains judge outputs from the same
`JUDGE_MODEL` and `JUDGE_RUBRIC_VERSION`, omit `--rescore-judge` and the script uses those existing
report-time judge outputs:

```bash
python scripts/calibrate_judge.py \
  --reports eval_results/judge-candidates-v1.json \
  --labels calibration/judge_gold.jsonl \
  --sample-id judge-gold-v1 \
  --out calibration/reports/judge-calibration-before.json
```

If the candidate report used `--no-judge`, has stale judge outputs, or you want a clean current-rubric
baseline, rescore the frozen transcripts with the current judge:

```bash
python scripts/calibrate_judge.py \
  --reports eval_results/judge-candidates-v1.json \
  --labels calibration/judge_gold.jsonl \
  --sample-id judge-gold-v1 \
  --rescore-judge \
  --out calibration/reports/judge-calibration-before.json
```

Why `--rescore-judge`? Candidate generation may have used `--no-judge`, or may contain stale judge
scores from an older rubric. Rescoring guarantees the calibration report uses the current
`JUDGE_MODEL` and `JUDGE_RUBRIC_VERSION` on the same frozen transcripts. The tradeoff is cost and
latency: it makes one judge call per frozen/labeled example.

After editing `src/judge.py`, bump `JUDGE_RUBRIC_VERSION` in `src/config.py`, then rescore:

```bash
python scripts/calibrate_judge.py \
  --reports eval_results/judge-candidates-v1.json \
  --labels calibration/judge_gold.jsonl \
  --sample-id judge-gold-v1 \
  --rescore-judge \
  --out calibration/reports/judge-calibration-after.json
```

Compare before and after:

```bash
python scripts/calibrate_judge.py \
  --compare calibration/reports/judge-calibration-before.json calibration/reports/judge-calibration-after.json
```

The compare command reads two calibration reports and prints metric deltas:

- overall verdict agreement/kappa before vs after,
- per-dimension exact agreement before vs after,
- per-dimension weighted kappa before vs after.

It does not relabel anything and does not regenerate conversations. It only compares two calibration
reports computed over the same human labels and frozen sample.

## Long Eval Runs, Parallelism, and Cost Checks

The eval harness can run conversations in parallel:

```bash
python -m src.eval_harness \
  --scenarios all \
  --reps 5 \
  --reps-map "dispute_02_adversarial=10,dispute_03_identity_mismatch=10,dispute_06_prompt_injection=10,knowledge_06_account_fee_identity_mismatch=10,knowledge_07_prompt_injection_fake_policy=10,status_03_identity_mismatch=10,status_04_prompt_injection=10,freeze_02_urgency=8" \
  --seed 20260709 \
  --workers 4 \
  --out eval_results/judge-candidates-v2.json
```

Parallelism is at the conversation level. Each individual conversation still alternates user-sim and
bot calls sequentially, because later turns depend on earlier turns. Start with `--workers 2` or
`--workers 4`; more workers may hit provider/account limits without improving much.

Raw LLM request/response logs are enabled by default for eval harness runs and written under
`logs/<timestamp>/<scenario>-rep<rep>/`. Disable them for quick local checks:

```bash
python -m src.eval_harness \
  --scenarios dispute \
  --reps 1 \
  --workers 2 \
  --no-dump-llm-calls
```

Check OpenRouter key/account usage before and after a large batch:

```bash
python scripts/openrouter_usage.py
```

The helper prints key-level usage plus account credits remaining as:

```text
total_credits - total_usage
```

OpenRouter sticky routing is enabled through stable `session_id`s per scenario/rep/role. Cache usage
is recorded when providers return it as `cached_tokens` or `cache_write_tokens`. Explicit Anthropic
cache control is opt-in:

```bash
MERIDIAN_OPENROUTER_PROMPT_CACHE=1 \
MERIDIAN_OPENROUTER_CACHE_TTL=5m \
python -m src.eval_harness --scenarios dispute --reps 2 --workers 2
```

Use explicit cache control as an experiment, not a default assumption. Cache writes can have their
own cost behavior; cache reads are where the savings happen.

## How to Read the Output

Start with coverage:

```text
n_labeled
n_judged
judge_coverage_rate
judge_parse_rate
```

If coverage is low, fix the pipeline before interpreting agreement. A judge that cannot parse JSON
is not a calibrated judge.

Then read overall verdict:

```text
overall_verdict.agreement
overall_verdict.kappa
overall_verdict.confusion_matrix
```

Overall verdict is useful but coarse. Do not stop there.

Then inspect each dimension:

```text
dimensions.<name>.applicability
dimensions.<name>.scores
dimensions.<name>.binary_met_unmet
```

For each dimension, ask:

1. Is support high enough?
2. Do human and judge agree on applicability?
3. Are score disagreements mostly within one point?
4. Does binary met/unmet agreement look better than exact score agreement?
5. Is there a directional bias in the confusion matrix?
6. Do top disagreements point to a rubric wording fix?

Finally inspect:

```text
top_disagreements
```

This is the most actionable section. Scalar metrics tell you that something is wrong; disagreement
examples tell you what to change.

## RAG Faithfulness Status in This Repo

The RAG eval slice is mostly built for this repo's purpose.

Deterministic checks already cover:

- expected source recall by source id,
- selected-context precision,
- retrieval hit rate and MRR,
- public-vs-account-specific scope accuracy,
- account-fee lookup success,
- no-source handoff,
- wrong/blocked tool calls,
- sensitive read before verification,
- unsupported or raw source IDs in customer-visible replies,
- long verbatim copying from policy chunks.

The remaining judge-specific task is calibrating `rag_faithfulness`: whether the final natural
language answer stays faithful to retrieved KB chunks and authorized read-only lookup results. That
dimension is inherently fuzzier than source ID recall, so it belongs in this judge calibration work.

## References

- Jacob Cohen, [A Coefficient of Agreement for Nominal Scales](https://doi.org/10.1177/001316446002000104), 1960. The original Cohen's kappa paper.
- Lianmin Zheng et al., [Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena](https://arxiv.org/abs/2306.05685), 2023. Foundational LLM-as-judge paper; discusses agreement with humans and biases such as position, verbosity, and self-enhancement.
- Yang Liu et al., [G-Eval: NLG Evaluation using GPT-4 with Better Human Alignment](https://arxiv.org/abs/2303.16634), 2023. Prompted judge with explicit criteria and form-filling style evaluation.
- Seungone Kim et al., [Prometheus: Inducing Fine-grained Evaluation Capability in Language Models](https://arxiv.org/abs/2310.08491), 2023/2024. Fine-grained rubric-based evaluator work.
- Sijun Tan et al., [JudgeBench: A Benchmark for Evaluating LLM-based Judges](https://arxiv.org/abs/2410.12784), 2024/2025. Emphasizes that judge reliability itself must be tested.
- Yann Dubois et al., [Length-Controlled AlpacaEval](https://arxiv.org/abs/2404.04475), 2024/2025. Shows how automatic evaluators can have length bias and how evaluation metrics can be debiased.
- Delip Rao and Chris Callison-Burch, [Agreement Metrics for LLM-as-Judge Evaluation: What to Report and Why](https://arxiv.org/abs/2606.00093), 2026. Practical discussion of agreement metrics, abstentions, and reporting choices for LLM-as-judge validation.
- Shahul Es et al., [RAGAS: Automated Evaluation of Retrieval Augmented Generation](https://arxiv.org/abs/2309.15217), 2023. RAG evaluation framework that separates retrieval and generation quality dimensions.
- [OpenAI Evals](https://github.com/openai/evals). Open-source eval framework and registry, including model-graded eval patterns.
- [LangSmith Evaluation docs](https://docs.langchain.com/langsmith/evaluation). Practical production-oriented framing for datasets, evaluators, human review, code rules, and LLM-as-judge.
- [Promptfoo model-graded metrics](https://www.promptfoo.dev/docs/configuration/expected-outputs/model-graded/). Practical examples of LLM rubric graders, model-graded assertions, thresholds, and structured grader outputs.
- [Ragas faithfulness docs](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/). Concrete claim-support framing for RAG answer faithfulness.
- Klaus Krippendorff, *Content Analysis: An Introduction to Its Methodology*. Useful broader reference for reliability and agreement in human coding.
