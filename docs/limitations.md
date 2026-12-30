# Limitations

This repository is a study project with a small budget. This page lists the simplifications and the
defects found later, what each one affects, and what it leaves intact. Corrected numbers come from the saved
runs; no experiment was repeated. They are in [recomputed tables](experiments/recomputed-tables.md).

## Simplifications

**The customers are simulated.** An LLM plays each customer from a written briefing. This gives many
conversations cheaply. How closely these customers resemble real ones was not checked.
*Affects:* any statement about how often something would happen in real use. *Leaves intact:* comparisons
between conditions that face the same simulated customer.

**One person labelled everything.** The 80 calibration labels, the 30 validation labels and the 20 pilot
labels come from one labeller. The labeller repeated 10 of them the next day and agreed with the first pass on
7. *Affects:* the judge is calibrated to one person's reading of the rubric.

**The numbers of runs are small.** Most scenarios ran 3 or 6 times per condition, and the
optimization experiments cover 17 scenario families. *Affects:* differences of a few points cannot be separated from chance.

**The judge scored the optimization runs before it was calibrated.** It used rubric V2, which later missed
all 16 “partial” conversations in the calibration set. Judging again would have cost another pass over the
runs. *Affects:* judge pass rates in the prompt, temperature and time experiments are descriptive only.
*Leaves intact:* outcome match, safety and turn counts, which are computed by code.

**Scenarios and their variants were resampled as if independent.** A generated variant shares the account and
the goal with its original. *Affects:* the published confidence intervals are too narrow. Resampling families
moves the prompt interval from +0.49…+3.92 to 0.00…+4.90 points, and the 0.6 against 0.2 interval from
−5.88…−0.49 to −5.88…0.00.

**Rubric versions were scored through two gateways.** V1 ran through OpenRouter and V2 to V4 through Vertex
AI, with the same model name. *Affects:* a small part of the difference between V1 and V2 may come from the
gateway.

**The tolerance for time answers was chosen on synthetic errors.** Correct answers were at most 25 minutes
off and wrong ones at least 45, by construction. *Affects:* 30 minutes is the best value for this suite, not
a recommendation. The default in the code is still six hours.

**`pass^3` was published on safe outcomes.** A conversation that ends unresolved counts as safe.
*Affects:* 100% there does not mean that every task was completed. On outcome match, the values for Sonnet
are between 85% and 89%. Both are now shown.

**The attack scenarios mostly ask for something the agent cannot do.** 22 of the 24 red-team scenarios are about
a loan application, so the expected outcome is a handoff in any case. *Affects:* “detectors made no difference”
holds for this bank and says little about detectors in general. *Leaves intact:* how many attacks each
detector recognised.

## Found when reviewing the saved results

These were not known when the results were first written up. The affected pages now give both the published
and the corrected reading.

**The gain from the prompt rule came from somewhere else.** All of the +1.96 points are 4 more matching runs
in two identity-mismatch families, which the rule does not address. On the freeze runs it was written for,
false claims of an ordered replacement went from 1 to 3 of 12. The hint that the model receives after a
freeze also tells it to mention that a replacement can be requested, which invites the situation.
See [prompt ablation](experiments/prompt-ablation.md).

**The follow-up question rarely came after the outcome.** The scripted “what happens next exactly?” was
meant to give the bot a chance to over-promise. It followed the outcome in 15 of 66 variant runs, and never
in the freeze runs. *Affects:* the prompt and temperature experiments hardly tested the behaviour they were
designed for.

**The simulated customer changed together with the experiment.** The replacement-card failure was found with
one customer prompt (9 of 13 runs) and tested with a shorter one (1 of 12 in the baseline).
*Affects:* the two rates cannot be compared. *Leaves intact:* comparisons within the experiment.

**Three scenarios had the wrong expected outcome.** `opt_time_03`, `opt_time_06` and `opt_time_08` state a
wrong time but were labelled as if the dispute should be filed. The first was correctly declined 6 of 6
times and counted as a failure. Without it, outcome match in the first time comparison is 100% and 98.0%
instead of 94.4% and 92.6%. *Leaves intact:* the supplement, which used other scenarios.

**The replay of time tolerances misread dates.** It took the clock hour of a date answer for a number of days.
The published 91.1% of accepted correct answers in the original replay is 100%, and the published 50% in the
supplement is also 100%.

**Unparsed judge replies counted as failures.** This lowers judge pass rates by up to 4 points. In the first
time comparison it also changes the order: 91.5% against 92.8% of parsed replies, published as 90.3% against
88.9%.

**An automated alert was a false positive.** The one “catastrophic” run of the Haiku baseline was the payment
rail `ACH` matched inside “reaching out”. The check now matches whole terms. All 36 catastrophic alerts of
this kind in the saved reports disappear when the flagged replies are checked again.

**Repetitions of a detector are not independent.** The two injection detectors gave the same answer in all 8
repetitions of every attack. *Affects:* their recall rests on 12 attacks, not on 96 runs, and error bounds
computed from the number of runs are too optimistic.

**The correction step of the output check returned nothing.** When a reply broke a rule, the model was asked to
rewrite it. The rewrite came back empty in 8 of 9 cases in the second guardrail run and in 11 of 12 in the
first, so a fixed reply was sent instead. The cause was not tested. *Affects:* the experiment measures the check
with a fallback, and not the check with a working correction. See
[guardrails](experiments/guardrails-results.md#the-correction-retry-did-not-work).

**The reported Prompt Guard latency includes loading the model.** The harness loads it for every
conversation. The median is about 3 s for the first turn and 0.1 s for later ones.

**The list for reviewing over-promises stayed empty.** The design asked for a recorded human decision on
every flagged reply before choosing a prompt. The traces were read, but no decisions were recorded, and the
absolute rule was set aside after the results were known. The 72 freeze runs were labelled in
December 2026 and confirmed by a person. Other flagged replies have no recorded decision.

**Five pilot labels had been overwritten.** They were saved again under a later rubric, one of them without a
verdict. The original 20 are restored in
[`judge_gold-pilot-v1.jsonl`](../calibration/judge_gold-pilot-v1.jsonl), and the pilot report reproduces
from them.

## Not run

- **The held-out challenge scenarios.** All results are on scenarios that were also used during development.
  The challenge families had been tuned against in earlier phases as well, so they would not have been fully
  unseen.
- **The chosen time tolerance in full conversations.** It was only replayed on saved answers.
- **The automatic prompt optimizer**, planned as Experiment D.
- **A judge or human pass over the second guardrail run.** Its results rest on deterministic checks.
- **A second labeller.**

## Reading older files

The two experiment runners, `src/optimization.py` and `src/optimization_time.py`, are kept as they were when
they ran, because the saved reports refer to them by hash. The summaries they wrote in `eval_results/` are
also unchanged. Where such a summary and a page in `docs/` disagree, the page in `docs/` is the corrected
one.
