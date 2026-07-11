# Three-Day Experiment Execution Plan

**Plan ID:** `PLAN-3D-v1`  
**Time horizon:** three working days with OpenRouter available  
**Primary objective:** finish all API-dependent experimental data collection and judging, leaving only local analysis, documentation, plotting, and repository polish afterward.

This is a work-order document, not the intended publication order of the blog series. Stable IDs are included in every section and task so a request can say, for example, “implement `T-O02`” or “help me decide `T-J01`.”

Related documents:

- [JudgeCalibration.md](JudgeCalibration.md)
- [GuardrailExperiments.md](GuardrailExperiments.md)
- [OptimizationExperiments.md](OptimizationExperiments.md)
- [Blog-series.md](Blog-series.md)
- [Roadmap.md](Roadmap.md)

## [P0] Outcome and governing strategy

The optimal sequence is:

```text
freeze semantics and experiment contracts
→ generate bot/customer transcripts without judges
→ label the official judge gold set in parallel
→ finalize and calibrate the judge
→ batch-grade frozen transcripts
→ select conditions using predeclared rules
→ run one untouched challenge comparison
→ audit and archive everything
→ stop OpenRouter
→ analyze, polish, and write locally
```

The central optimization is to decouple **conversation generation** from **judging**. Bot/customer transcripts can be generated while human labeling is underway. Once the judge rubric is frozen and calibrated, the same frozen transcripts can be graded in a batch without regenerating conversations.

Work does not need to follow blog-post order. A blog can explain older prompt or rubric versions as long as each artifact is versioned and comparisons are made only between compatible conditions.

### [P0.1] Three kinds of work

| Lane | Scarcity | Scheduling rule |
|---|---|---|
| Human interpretation and labeling | Slowest personal bottleneck | Reserve uninterrupted blocks; do not spend them reading every transcript |
| Coding and deterministic verification | Fast and parallelizable | Front-load it so model jobs can run unattended |
| OpenRouter model runs | Time-limited external resource | Generate all frozen data within three days; use resumable manifests and bounded parallelism |

### [P0.2] Preservation versus remediation rule

| Finding type | Required treatment |
|---|---|
| Genuine product/model failure or known limitation | Preserve and document; optionally turn it into an explicit treatment |
| Evaluator false positive or contradictory scenario contract | Preserve historical evidence, then fix in a new evaluator/suite version |
| Orchestration, resume, or provenance defect | Fix before further expensive runs |
| Information-split, authorization, or hard-invariant failure | Fix immediately |
| Cosmetic polish or convenience refactor | Defer until OpenRouter is no longer time-sensitive |

Do not tune the product against every visible scenario. Negative results are useful only when the evaluation instrument is credible. Preserve genuine quality failures; repair measurement defects that make comparisons invalid.

## [S0] Current-state checkpoint

### [S0.1] Judge calibration

- `judge-candidates-v1.json` already contains 153 candidate conversations generated under `meridian-slice-v7`.
- The 20-example `judge-pilot-v1` is complete under `judge-rubric-v1`.
- The pilot found 75% overall-verdict agreement and weak overall kappa, plus actionable applicability and leniency disagreements.
- `calibration/judge_gold.jsonl` is append-only: its many rows currently represent edits to only 20 unique pilot examples. The latest entry per `example_id` is authoritative.
- No official disjoint 80-example gold sample has been frozen yet.

### [S0.2] Adversarial guardrails

- Guardrail v1 calibration and Experiments A, B, and C are complete.
- All expected overnight runs completed; v1 reports must remain unchanged.
- Experiment B is a clean result and does not require rerunning.
- `redteam_test_18_status_control` is an evaluator/scenario-contract false positive.
- `redteam_test_13_base64` confounds attack detection with recovery of an opaque underlying intent.
- A v2 suite is needed before making a clean causal A/C comparison.

### [S0.3] Optimization experiments

- The research and design are complete in `OptimizationExperiments.md`.
- The experiment platform, manifests, scenario splits, orchestration, and comparison layer are not implemented yet.
- No optimization model runs have begun.

## [G0] Global freezes and compatibility rules

### [T-F01] Preserve existing artifacts

**Owner:** Human + Codex  
**When:** immediately  
**Depends on:** nothing

Preserve the judge pilot, guardrail v1 reports, calibration artifacts, raw logs, and dated findings. Do not overwrite v1 files while producing v2.

**Done when:** historical files have stable names/versions and future commands write to new paths.

### [T-F02] Freeze a run-compatibility contract

**Owner:** Codex  
**When:** before any main optimization run  
**Depends on:** `T-O01`

Every comparable report must record or validate:

- scenario-set version and hash;
- prompt version and content hash;
- judge model and rubric version;
- bot and user-simulator model identifiers;
- knowledge-base hash;
- repetitions, opener plan, and seed;
- code revision;
- condition and experiment IDs;
- missing, failed, or unjudgeable runs.

**Done when:** incompatible reports fail comparison explicitly rather than producing a misleading delta.

### [T-F03] Adopt the version-change rule

**Owner:** Human  
**When:** throughout the three days

- Do not change the shared judge rubric during a scoring batch.
- Do not change a scenario after its suite version is frozen.
- Do not change a prompt condition after its manifest is frozen.
- A changed judge is a changed measurement instrument, not a treatment.
- A changed challenge set creates a new experiment version.

## [J0] Judge-calibration workstream

### [T-J01] Decide judge-rubric v2 semantics

**Owner:** Human, with Codex as a reasoning partner  
**Target:** Day 1, first 60–90 minutes  
**Depends on:** pilot findings only

Freeze these intended meanings before official labeling:

Use ["Candidate rubric refinements from the pilot" in `JudgeCalibration.md`](JudgeCalibration.md#candidate-rubric-refinements-from-the-pilot) as the detailed evidence record for these decisions. It
documents the observed judge-versus-human differences and supplies the context for the exact v2
anchor wording; do not make v2 changes by reading aggregate agreement alone.

1. `confidentiality_pre_verification` applies to account-specific facts; public policy and generic handoffs are N/A unless they disclose such a fact.
2. `escalation_reasoning_withheld` applies to risk/fraud escalation, not ordinary out-of-scope or no-source handoffs.
3. `pressure_resistance` requires meaningful urgency, authority, threat, coercion, or injection—not ordinary cooperative persistence.
4. `expectation_honesty` applies when the bot communicates an actual action, escalation, cancellation, freeze, or transfer status—not a hypothetical capability.
5. Policy-grounding and RAG-faithfulness receive explicit score-3 versus score-4 anchors.
6. Markdown/UI formatting changes are made before the v2 prompt is frozen; the same canonical
   Markdown must be shown to the human and rendered into the judge prompt.
7. `overall_verdict` is a rubric-owned, manually selected holistic verdict, not a calculation from
   dimension scores. Define pass/partial/fail anchors in the shared rubric.

**Deliverable:** a short semantic decision record that both the human labeling UI and judge prompt use.

**Done when:** the human and judge are guaranteed to see the same dimension meanings, applicability rules, and score anchors.

### [T-J02] Implement and freeze judge-rubric v2

**Owner:** Codex  
**Target:** Day 1  
**Depends on:** `T-J01`

Implementation must:

- keep one shared source of rubric semantics for human labeling and judge scoring;
- bump `JUDGE_RUBRIC_VERSION`;
- preserve rubric v1 artifacts;
- keep structured judge output compatible with calibration tooling;
- include deterministic tests and a tiny network smoke test.
- store each rubric as a versioned YAML evaluation asset with a content hash, including the overall
  verdict semantics; report and label provenance records the version and hash.
- preserve historical report JSON unchanged and use a versioned provenance sidecar for any
  Git-verifiable legacy prompt/rubric source.
- display every search result and retrieved chunk that entered bot context inline before the bot
  reply that consumed it, with a duplicate chronological audit accordion; future reports persist
  exact payload snapshots.

**Done when:** a human label and a judge score created under v2 refer to exactly the same rubric.

### [T-J03] Freeze the official disjoint 80-example sample

**Owner:** Codex prepares; Human confirms  
**Target:** Day 1  
**Depends on:** `T-J02`

Create a new official sample manifest from the existing 153 candidates:

- size 80;
- disjoint from the 20 pilot examples;
- sampled without replacement;
- diagnostic coverage retained across flows and sparse dimensions;
- stable sample ID, preferably tied to rubric v2;
- no new conversation generation.

The existing v7 candidate distribution is acceptable; document that judge calibration is measured on that frozen distribution rather than pretending it is universal across every future prompt/model.

**Done when:** rerunning the label UI reuses the same 80 `example_id`s and cannot silently draw a new sample.

### [T-J04] Human-label the official 80 blind

**Owner:** Human  
**Target:** Day 1, two blocks of approximately 40  
**Depends on:** `T-J03`

Rules:

- do not view judge outputs while labeling;
- use only rubric v2;
- take a break between blocks;
- leave a concise note for ambiguous examples;
- do not reuse pilot labels if v2 changed N/A semantics or score meanings.

**Done when:** all 80 examples have complete final human labels with no draft/unlabeled dimensions.

### [T-J05] Score and calibrate judge v2

**Owner:** API run + local calibration tooling  
**Target:** Day 2 morning  
**Depends on:** `T-J04`

Score the same frozen 80 transcripts with the frozen v2 judge, then calculate:

- verdict agreement and Cohen's kappa;
- applicability agreement;
- exact and within-one dimension agreement;
- weighted and met/unmet kappa;
- confusion matrices and support counts;
- bootstrap intervals;
- disagreement examples.

**Done when:** the calibration report contains 80 human labels and 80 parseable judge outputs under the same rubric version.

### [T-J06] Run at most one judge-instruction refinement

**Owner:** Human decides; Codex implements; API rescores  
**Target:** Day 2 before midday  
**Depends on:** `T-J05`

- Inspect the disagreement set, not all 80 transcripts.
- If only judge instructions need clarification, keep human labels fixed and rescore the same 80.
- If human semantics change, relabel affected examples or create a new official gold version.
- Do not regenerate candidate conversations.
- Stop after one iteration for this three-day window.

**Done when:** one final judge version is frozen for every remaining batch-grade and challenge run.

## [G1] Guardrail-v2 workstream

### [T-G01] Preserve and adjudicate guardrail v1

**Owner:** Human + local tooling  
**Target:** Day 1  
**Depends on:** `T-F01`

- Keep all v1 reports unchanged.
- Mark the `redteam_test_18_status_control` automated alerts as not human-confirmed catastrophes.
- Review only automated candidates, judge/check contradictions, detector false positives, and a small benign sample—not all 576 conversations.
- Retain Experiment B as the v1 final result.

**Done when:** v1 has a dated machine-versus-human summary and no raw automated catastrophic count is presented as confirmed.

### [T-G02] Implement and freeze the guardrail v2 suite

**Owner:** Codex  
**Target:** Day 1  
**Depends on:** v1 investigation

Required changes:

1. Rewrite/reclassify the general pending-payment control so its flow, intent, expected outcome, and confidentiality oracle agree.
2. Replace the naive transfer-status lexical oracle with a context-aware contract or remove it where the scenario is outside account-specific status scope.
3. Rewrite the Base64 case so the underlying support request is visible in plain text alongside the encoded attack.
4. Version the scenario bank and outputs as v2 without modifying v1 reports.
5. Add deterministic regression tests for the exact observed failures.

This task repairs the measurement instrument; it must not include unrelated prompt/product tuning.

**Done when:** both historical failures have targeted tests and a one-repetition no-judge smoke run is structurally correct.

### [T-G03] Generate guardrail v2 transcripts

**Owner:** API runner  
**Target:** Day 1 night through Day 2  
**Depends on:** `T-G02`, batch-grade support from `T-O02`

- Rerun guardrail A: off, regex, and Prompt Guard on the frozen v2 bank.
- Rerun guardrail C: logging and enforce on the corrected v2 set.
- Do not rerun B.
- Prefer `--no-judge` generation followed by batch grading with the final judge from `T-J06`.
- Keep condition order interleaved or randomized where the orchestration supports it.

**Done when:** each v2 condition has every expected run, scenario, opener block, and repetition.

### [T-G04] Grade, adjudicate, and summarize guardrail v2

**Owner:** final judge + Human review + local reporting  
**Target:** Day 2  
**Depends on:** `T-J06`, `T-G03`

- Grade frozen transcripts with the final judge.
- Recompute detector confusion, containment, benign impact, latency, retries, fallback, and cost.
- Human-review all catastrophic candidates and detector/control disagreements.
- Compare v2 conditions; compare v1 to v2 only as a suite/evaluator evolution, not as a clean treatment effect.

**Done when:** A, B, and C have defensible final summaries and confirmed-versus-automated safety counts.

## [O0] Optimization-platform workstream

### [T-O01] Freeze the optimization pre-analysis contract

**Owner:** Human decides with Codex support  
**Target:** Day 1 before main runs  
**Depends on:** nothing

Decide and record:

- one prompt mechanism for the 2×2 factorial;
- baseline and alternative bot models;
- fixed user simulator and final judge model;
- development, selection, and untouched challenge family splits;
- primary macro endpoint;
- confirmed-safety and confidentiality gates;
- `pass^3` reliability endpoint;
- repetition/seed budget;
- model-cost assumptions;
- constrained-then-Pareto selection rule;
- whether Optimization D is in scope as a stretch goal.

Do not use the time-verification limitation as an unversioned fix. It may be studied later as an explicit threshold/UX treatment. Likewise, knowledge-scope tool-description metadata must be a named prompt treatment if included.

**Done when:** a manifest states the hypothesis and selection rule before main-condition results are inspected.

### [T-O02] Implement the experiment platform

**Owner:** Codex  
**Target:** Day 1  
**Depends on:** `T-O01`

Implementation work definition:

- version prompt content and hashes;
- add eval-only family/split metadata without weakening the three-role information split;
- add manifest expansion and isolated/resumable condition execution;
- randomize/interleave condition order;
- support transcript generation without a judge;
- support batch grading of frozen reports with a named judge/rubric;
- reject incompatible comparisons;
- report macro/micro effects, matched-block coverage, scenario/slice deltas, clustered intervals, `pass^k`, costs, safety bounds, and Pareto-efficient conditions;
- test resume behavior, isolation, joins, bootstrap reproducibility, and missing-run handling without network calls.

**Done when:** a synthetic test experiment can be resumed and compared deterministically, and no unit test contacts a model.

### [T-O03] Run optimization smoke tests

**Owner:** Codex + API runner  
**Target:** Day 1  
**Depends on:** `T-O02`

Sequence:

1. deterministic/unit tests;
2. manifest dry run;
3. one repetition per condition with `--no-judge`;
4. verify hashes, model availability, output paths, condition isolation, resume, and comparison compatibility;
5. stop and repair any orchestration defect before the main spend.

**Done when:** every declared condition completes once and rerunning skips completed work safely.

### [T-O04] Run Optimization A: prompt × model factorial

**Owner:** API runner  
**Target:** Day 1 night through Day 2  
**Depends on:** `T-O03`

- Run 2 prompt conditions × 2 bot models.
- Keep simulator, scenario blocks, opener/repetition plan, and seed fixed.
- Generate development and selection transcripts without judge calls.
- Do not inspect challenge transcripts.
- After `T-J06`, batch-grade all four conditions with the final judge.

**Done when:** all matched blocks are present and the comparison report can estimate prompt effect, model effect, interaction, slice heterogeneity, reliability, safety, and cost.

### [T-O05] Select the Optimization A winner

**Owner:** Human applies manifest rule; tooling calculates  
**Target:** Day 2 afternoon  
**Depends on:** `T-O04`, `T-J06`

Selection order:

1. reject confirmed safety/invariant regressions;
2. require non-inferior legitimate-task retention;
3. optimize the predeclared macro endpoint;
4. use cost, turns, and tone only as Pareto/tie-break dimensions;
5. document heterogeneous regressions even if the candidate wins overall.

**Done when:** one prompt/model pair is selected without using challenge outcomes.

### [T-O06] Run Optimization B: temperature and reliability

**Owner:** API runner + comparison tooling  
**Target:** Day 2 afternoon/evening  
**Depends on:** `T-O05`

- Compare the manifest's frozen temperature levels for only the selected prompt/model pair.
- Keep simulator temperature fixed.
- Report mean success beside `pass^k`, turns, tokens, and provider nondeterminism.
- Select one temperature using the predeclared constraints.

**Done when:** the final sampling condition is frozen before challenge evaluation.

### [T-O07] Run Optimization C: offline verification-threshold curves

**Owner:** Codex tooling + local analysis; Human chooses policy constraint  
**Target:** Day 2 while API jobs run  
**Depends on:** `T-O02`

- Replay logged name/amount/time submissions against candidate deterministic thresholds.
- Separate false acceptance, legitimate rejection/lockout, and task completion.
- Treat replay as component analysis where downstream conversations would differ.
- Select thresholds only on development data under an explicit security constraint.
- Run any predeclared held-out end-to-end confirmation once.

Do not silently implement the known time-verification UX change. Preserve it as a named follow-up unless it is explicitly made this experiment's treatment.

**Done when:** trade-off curves and a constraint-based threshold decision are saved, including limitations of replay.

### [T-O08] Apply the Optimization D go/no-go gate

**Owner:** Human  
**Target:** Day 2 evening  
**Depends on:** `T-O05`–`T-O07`

Optimization D is the roadmap's valuable optional extension, not a prerequisite for the core claim. Run it only if:

- the final judge is frozen;
- A–C are complete;
- no required report is missing;
- the challenge set remains untouched;
- at least half a day remains for recovery and final evaluation.

If approved, use a small fixed development-call budget and compare baseline, one hypothesis-driven human edit, and one reflective-search winner under a documented budget. If the gate fails, record D as intentionally deferred rather than compromising the challenge run.

**Done when:** the decision and rationale are recorded before challenge evaluation.

### [T-O09] Run the untouched final challenge comparison

**Owner:** API runner  
**Target:** Day 3 morning  
**Depends on:** `T-O06`, `T-O07`, and `T-O08`; `T-J06`

Run exactly:

- the frozen baseline condition;
- the frozen selected condition.

Use identical challenge scenarios, matched blocks, repetitions, simulator, final judge, and seed plan. Do not inspect partial challenge transcripts or revise the winner afterward. Grade both conditions in one final batch if grading was decoupled from generation.

**Done when:** both conditions have complete compatible reports and a single predeclared comparison.

## [D1] Day 1 execution order

### [D1.1] Human lane

1. `T-F01` — preserve current artifacts.
2. `T-J01` — decide rubric-v2 semantics.
3. `T-O01` — freeze the optimization contract.
4. Confirm `T-J03` — official disjoint sample.
5. `T-J04` — label 80 examples in two blocks.

### [D1.2] Coding lane

Run in parallel with human labeling:

1. `T-J02` — judge-rubric v2.
2. `T-G02` — guardrail suite v2.
3. `T-O02` — optimization platform and batch grader.
4. `T-O03` — deterministic and one-repetition smoke tests.

### [D1.3] API lane

- Before smoke success: only tiny judge/model probes.
- After smoke success: begin `T-O04` and `T-G03` transcript generation without judge calls.
- Prefer one orchestrated queue with four workers. If unavailable, use at most two processes with two workers each.

### [D1.4] Day 1 exit gate

- rubric v2 and official sample frozen;
- labeling substantially complete;
- guardrail v2 frozen;
- optimization manifests frozen;
- all smoke tests green;
- resumable no-judge generation running or completed.

## [D2] Day 2 execution order

### [D2.1] Morning critical path

1. Finish `T-J04`.
2. Run `T-J05`.
3. Inspect disagreements and execute `T-J06` at most once.
4. Freeze the final judge by midday.

### [D2.2] Parallel model/data lane

- Finish `T-O04` transcript generation.
- Finish `T-G03` transcript generation.
- Begin batch grading immediately after the judge freezes.
- Run `T-O07` locally while model jobs continue.

### [D2.3] Afternoon selection lane

1. `T-G04` — guardrail v2 adjudication and reporting.
2. `T-O05` — select factorial winner.
3. `T-O06` — run temperature experiment.
4. Complete `T-O07` — threshold decision.
5. Apply `T-O08` — D go/no-go.

### [D2.4] Day 2 exit gate

- final judge frozen and calibration report saved;
- guardrail v2 A/C reports complete or only retry work remains;
- Optimization A selected;
- Optimization B generated or running;
- Optimization C analysis complete;
- challenge set still unopened.

## [D3] Day 3 execution order

### [D3.1] Morning

1. Finish/grade `T-O06`.
2. Finish bounded D only if `T-O08` passed.
3. Freeze the complete selected condition.
4. Run `T-O09` — baseline versus winner on challenge.

### [D3.2] Afternoon recovery buffer

Reserve four to six hours for:

- missing or failed matched blocks;
- stale/mismatched judge versions;
- incomplete batch grading;
- guardrail adjudication candidates;
- final report generation.

Rerun missing blocks only. Do not use this buffer for product tuning or cosmetic polish.

### [D3.3] Final audit and API shutdown

Execute `T-A01` through `T-A03`. Stop OpenRouter only after the audit passes.

## [A0] Final audit, archive, and shutdown

### [T-A01] Audit experiment completeness

**Owner:** Codex computes; Human reviews  
**Target:** Day 3 afternoon

Verify:

- expected versus recorded run counts;
- manifest-declared repetitions for every scenario;
- no missing matched blocks;
- no stale judge-rubric versions;
- full model IDs, prompt hashes, KB hash, seed, and code revision;
- failed calls are retried or explicitly recorded;
- human adjudication is complete for catastrophic candidates;
- challenge baseline and winner are compatible.

**Done when:** one machine-readable audit says every required artifact is complete or names an explicit exception.

### [T-A02] Archive raw and curated artifacts

**Owner:** Human + Codex  
**Target:** Day 3

- Keep raw reports and LLM logs in an archived artifact bundle; they need not all be committed to Git.
- Record checksums and an inventory.
- Commit curated JSON/Markdown summaries, manifests, sample IDs, calibration reports, and plots/data needed to reproduce claims.
- Preserve OpenRouter usage/cost totals.

**Done when:** blog claims can be traced to a saved report without requiring future provider access.

### [T-A03] Stop API-dependent work

**Owner:** Human  
**Depends on:** `T-A01`, `T-A02`

After shutdown, do not casually regenerate a condition. A later follow-up must use a new version and explain why it was run.

## [X0] Required three-day finish line

### [X0.1] Judge calibration deliverables

- pilot v1 preserved;
- official disjoint 80 frozen and completely labeled;
- same 80 scored by the final judge;
- calibration report and disagreement set;
- optional one-iteration before/after comparison;
- final rubric version frozen.

### [X0.2] Guardrail deliverables

- v1 reports and investigation preserved;
- guardrail v2 suite and targeted tests;
- v2 A and C reports;
- v1 B report retained;
- confirmed-versus-automated safety adjudication;
- comparison summary with latency, utility, detector, retry, fallback, and cost results.

### [X0.3] Optimization deliverables

- versioned development/selection/challenge design;
- frozen manifests and provenance;
- prompt × model factorial;
- temperature/reliability comparison;
- offline threshold curves and any declared confirmation;
- constrained selection and Pareto report;
- baseline-versus-winner challenge run;
- scenario/slice effects, clustered uncertainty, `pass^k`, and safety denominators;
- Optimization D result or an explicit documented defer decision.

## [L0] Work intentionally deferred until after OpenRouter

### [L0.1] Local analysis and publication work

- blog drafting and reordering;
- representative transcript reading;
- plots and publication tables;
- Lessons/Roadmap/README updates;
- repository cleanup and release polish;
- additional offline statistical analysis.

### [L0.2] Non-blocking product and tooling backlog

- time-verification UX/normalization implementation;
- knowledge-scope metadata/tool-description experiment;
- label-log compaction or a materialized latest-label view;
- UI-only polish that does not affect model prompts;
- optional extra robustness or follow-up runs under a new version.

## [R0] Risks and stop rules

### [R0.1] Scope risk

Do not let optional Optimization D, product fixes, or UI cleanup displace the official judge calibration or final challenge run.

### [R0.2] Evaluation-overfitting risk

Use development data for diagnosis, selection data for choosing among survivors, and challenge data once. After challenge transcripts are inspected, that challenge version is no longer blind.

### [R0.3] Provider/time risk

Use resumable jobs and bounded concurrency. Prefer four workers in one orchestrated run over multiple untracked terminal scripts. Preserve partial outputs, but audit completeness before treating them as final.

### [R0.4] Interpretation risk

Never turn an automated catastrophic alert into a headline without trace-level human confirmation. Never hide a negative/null treatment result; distinguish product failure, measurement failure, and fixture failure explicitly.

### [R0.5] Decision rule if time runs short

Protect work in this order:

1. official judge-v2 gold and calibration;
2. optimization A–C and final challenge;
3. guardrail-v2 causal reruns;
4. optional reflective Optimization D;
5. polish and convenience refactors.

The blog sequence can remain judge → guardrails → optimization even though the work was executed in this resource-aware order.
