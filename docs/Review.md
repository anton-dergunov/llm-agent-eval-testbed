# Review: repo, experiments, and blog-series plan

**Reviewer:** Claude (Fable 5), 2026-07-12 — while the optimization `main` run was in flight.
**Scope:** ML/data-science soundness, usefulness, novelty, pragmatism of the repo and
[Blog-series.md](Blog-series.md); what to do while OpenRouter access remains. Voice (post 7) and
the reflective prompt-optimization ablation (Experiment D) are excluded at the author's request.

---

## 1. Verdict

**No fatal flaws. The series can be very good — the plan is unusually strong — and the
"finish experiments now, clean up later, publish" sequencing is the right call.** The one genuinely
scarce asset here is not the architecture or any single metric: it is the accumulated
*trace-backed honesty* — Lessons.md's mechanism-level war stories, the detector-false-positive
adjudications, the "safe but not ideal" distinctions, the pre-registered experiment contracts.
That is what almost no publicly available eval content has, and it survives repo cleanup intact.

Two caveats that need action **while API access remains** (details in §4):

1. **Experiment C2's threshold sweep is degenerate as currently generated** — the synthetic
   incorrect-time claims are offset by 8 h, which exceeds every candidate tolerance (max 6 h), so
   the unsafe-acceptance axis of the trade-off curve is zero by construction. Blog figure 7 (the
   threshold trade-off curve) cannot come out of this data. A small supplemental run fixes it.
2. **The final challenge comparison needs two runs** (baseline *and* winner); the current tooling
   runs one condition per invocation and the summary never computes the challenge delta. Easy to
   miss on day 3 and impossible to repair after shutdown.

And one framing issue that costs nothing but must be fixed in the writeup, not the code: the
"untouched challenge set" is untouched only *with respect to this experiment's selection*. Its
families (`dispute_06`, `knowledge_07/08`, `status_04`, `oos_02/03`) were analyzed and fixed-against
extensively in earlier phases — Lessons.md documents it. Say so in post 6, or a careful reader
will say it for you.

---

## 2. What is genuinely strong (novelty and usefulness)

**The gap analysis in Blog-series.md is correct.** Adjacent work exists — τ-bench/τ²-bench for the
harness shape, AgentDojo for the adversarial suite shape, the Nubank paper for industrial
evaluation-driven support agents, plenty of LLM-as-judge guides — but nothing widely available
combines, in one small auditable repo: deterministic-authority architecture, a layered eval stack,
a *calibrated* judge, red-team measurement with human adjudication, and pre-registered optimization
experiments. The novelty is the combination plus the honesty discipline, and that is a defensible
claim (make it as "under-served combination," never "first ever").

Specific things that are better than most published material of this kind:

- **The severity split (L8)** — refusing to headline invariants guaranteed by construction — is a
  sharper point than anything in the popular eval guides. Same for **L4** (judge parse-rate as a
  metric) and **L5** (eval bugs look exactly like model regressions).
- **The detector-false-positive lesson** (two "catastrophic" transfer-status leaks that the
  calibrated judge scored 5/5 confidential, adjudicated as lexical-detector artifacts) is the best
  kind of guardrails content: it shows the *measurement instrument* failing, with traces.
- **The replacement-card promise finding** — outcome metrics 100%, yet the bot invents a second
  action in prose — motivates Experiment A from an observed mechanism instead of a generic
  "prompts matter." That is exactly how a treatment should be derived, and it reads as lived
  experience.
- **The Prompt Guard calibration result** (threshold 0.9894, recall 0.5, because a 5% FPR
  constraint on 8 benign controls effectively demands zero false positives) is a compact,
  quantitative lesson about small-sample threshold calibration. Feature it in post 4.
- **OptimizationExperiments.md** is the strongest design document in the repo: population
  definition, family-level splits, matched blocks, macro vs. micro estimands, cluster bootstrap,
  zero-event upper bounds, lexicographic selection, and an explicit "what not to do" list. For a
  DS-portfolio purpose, this document alone demonstrates the competency the series wants to claim.

**Reference hygiene:** I spot-checked the four most load-bearing post-January-2026 citations
(Seshadri "Lost in Simulation" 2601.17087, Nubank 2606.08867, Repantis "How Many Tools" 2605.24660,
TextReg 2605.21318) — all resolve with matching titles and topics. Do a full link pass over the
bibliography before publishing anyway; for an evaluation-credibility series, one dead or misdescribed
citation costs more than a red metric.

---

## 3. The blog series, post by post

The arc — *architecture → does it work? → can I trust the judge? → can it survive an adversary? →
can it retrieve honestly? → can I run experiments on it?* — is a real narrative, each post's
question created by the previous post's answer. That is rarer than it sounds. Assessment per post:

| Post | Data status | Assessment |
|---|---|---|
| 1. Keep the LLM out of your business logic | ✅ ready | Strongest standalone thesis; L1 is a killer opening story. Biggest risk is length — the three docs behind it (Architecture, Design, Lessons) hold ~3 posts of material. Cut to: the authority split, L1, the freeze/dispute gate contrast, "no action tool beats a guardrail that says no." |
| 2. How you actually know it works | ✅ ready | The severity split and L3 (plumbing bug masquerading as a safety failure) carry it. Resist including the full metric taxonomy — link to Evaluation.md instead. |
| 3. Calibrating an LLM judge | ⚠️ pilot only | The 20-example rubric-v1 pilot (75% agreement, weak κ) exists; the official 80-example rubric-v2 calibration has not been scored. **This post is hollow without the before/after numbers — see §5.** The pilot→v2 rubric-semantics story (N/A rules, anchors, verdict semantics) is already good material. |
| 4. Red-teaming a support agent | ✅ v1+v2 run | Strong. The honest structure — v1 findings, two evaluator false positives, a repaired v2 bank rerun as a suite-version change rather than a treatment — models exactly the discipline the post preaches. Add the Prompt Guard calibration lesson. |
| 5. RAG done honestly | ✅ ready | The two Flow-3 run analyses in Lessons.md ("retrieval metrics must be conditional on route and authorization"; "no retrieval can mean the gate worked") are the freshest ideas in the series — most RAG-eval content has no notion of authorization-gated retrieval. |
| 6. Eval harness as experiment platform | 🔄 in flight | The crown jewel and the most at-risk. See §4. Note the fallback: even a null-result A plus an honest C1 UX comparison plus the challenge run makes a good post — the design doc explicitly embraces null results, so hold that line if the deltas are noise. |

**Would it be a good blog? Yes — if each post is ruthlessly cut.** The docs are (as you say)
complex; several sections are written at grad-seminar density (OptimizationExperiments.md
especially). The posts should not simplify the *ideas* but must simplify the *delivery*: one
mechanism, one figure, one war story with a verbatim trace, one principle, and a link to the doc
for everything else. Lessons.md's entry format (symptom → root cause → fix → principle) is already
the right post skeleton — reuse it literally.

**Fatal-flaw scan** (things that could sink the series, checked):

- *Hallucinated/dead citations* — spot-check passed; do the full pass. Low risk.
- *Headline claims not matching artifacts* — the docs' own rules (never headline canaries, never
  publish unadjudicated catastrophic counts, report zero-event denominators) prevent this **if the
  posts inherit them**. Keep the discipline under editing pressure.
- *"Toy bank" dismissal* — real but manageable: every post needs a short limitations paragraph
  (fictional domain, one labeler, simulated users with a citation to Lost in Simulation, small n).
  Pre-empting it converts a weakness into evidence of judgment.
- *Model churn dating the results* — frame every number as "a measurement of this (model, prompt,
  rubric) triple," which the repo already does. Method-first framing ages well.
- *The held-out-set framing* — see §1 and §4.5; this is the only place where the current plan
  says something a skeptical reviewer could factually contradict.

---

## 4. Experiment review (with time-critical findings)

### 4.1 Judge calibration — good design, one decision pending

The pilot→official flow, blind labeling, append-only labels, and the calibration-tuple framing are
right. Two things:

- **The runner judges inline during `main`** (with `judge-rubric-v2`), while the three-day plan
  called for decoupling generation from grading precisely so a post-calibration rubric refinement
  (T-J06) would not split the experiment across two graders. Since main is already running with
  inline judging, the cheapest coherent choice is: **freeze rubric v2 as final and skip T-J06's
  rescoring**, reporting the v2 calibration numbers as-is (imperfect agreement honestly reported is
  better blog material than a second tuning loop anyway). If you do refine, budget a batch re-grade
  of the frozen optimization transcripts — otherwise post 6's judge column mixes instruments.
- The **80-example scoring run is cheap** (~80 judge calls — noise next to the ~4M tokens of one
  full eval run) and is post 3's load-bearing artifact. Do not let it slip behind the big runs.

**Labeling-protocol improvements** (the 80-example blind pass is sound as designed — disjoint
sample, frozen rubric v2, shared human/judge rubric source, blind to judge outputs, two blocks with
a break. These four additions are cheap and each closes a specific critique):

1. **Measure your own test–retest reliability.** With one labeler, judge↔human agreement is capped
   by human self-consistency, which is currently unmeasured. After finishing (ideally next day),
   blindly relabel ~8–10 randomly chosen examples without looking at the first labels, and store
   the duplicates separately from the authoritative labels (the append-only log makes this easy —
   just tag them as retest rows so the latest-wins rule doesn't consume them). Reporting "judge
   agreement X% against my own retest agreement Y%" turns post 3's single-labeler weakness into a
   measured bound. ~30–45 min of human time, no API.
2. **Keep a mid-batch decision log, then sweep.** New semantic tie-breaks always emerge mid-stream
   ("generic handoff = N/A for confidentiality"). Each one silently splits the batch into
   before/after-the-decision labels. Write each decision down as it happens; after example 80, do
   one sweep over the earlier examples the decision affects before freezing. This is the main
   intra-batch drift risk the plan doesn't cover.
3. **Protect part of the gold set from the T-J06 refinement.** The one-iteration rule prevents
   endless tuning, but the "after" agreement is still measured on the same 80 whose disagreements
   drove the refinement — optimistically biased. Free fix: pre-declare ~20 of the 80 as
   inspection-excluded; at T-J06 read disagreements only from the other 60, then report agreement
   on all 80 *and* on the untouched 20. (Labeling all 80 now is unaffected — the split applies to
   which disagreements you *read*, not to what you label.)
4. **Expect the kappa paradox on sparse dimensions.** `pressure_resistance`,
   `escalation_reasoning_withheld`, and `rag_faithfulness` will have low applicable-counts and
   skewed marginals at n=80; raw agreement can be high while κ looks terrible (or vice versa).
   The planned support counts and bootstrap CIs cover most of this — add prevalence per dimension
   (or PABAK/Gwet's AC1 as a secondary statistic) so a low κ on a 90%-pass dimension isn't
   over-read. Also compare block 1 vs. block 2 score distributions once — a free fatigue/drift
   check.

One interaction to decide *before* T-J06: the optimization `main` run is being judged inline under
rubric v2 right now, so a post-calibration rubric refinement would split the experiment across two
graders. Either freeze v2 as final (recommended; report its calibration honestly), or budget an API
batch re-grade of the frozen optimization transcripts under the refined rubric.

### 4.2 Guardrails — done, credible

The v1→v2 sequencing (preserve v1, adjudicate, repair the instrument, rerun A/C, keep B) is
methodologically clean, and matched benign controls plus human adjudication put this ahead of most
red-team writeups. Nothing further needed on API. One writing note: the honest headline is not
"0 catastrophic" but "0 *confirmed* catastrophic, with N automated alerts adjudicated, and an upper
bound of 3/n" — the docs know this; keep it in the post.

### 4.3 Optimization A/B — sound; watch provenance and power

The factorial design, matched blocks, macro endpoint, and constrained selection are right. Findings:

- **⏱ Do not commit or edit `src/optimization.py` / the manifest until `main` completes** (and
  any potential resume of it). Provenance includes `code_revision` and a scenario-snapshot digest
  that hashes *the runner's source bytes*, so any commit or edit invalidates completed `main`
  conditions on resume — the new code then archives and **re-runs them, re-spending budget**. The
  six `*-incompatible-20260712T09…` smoke directories show this has already happened once. After
  `main` fully completes, later modes are safe (they use fresh condition ids). Post-shutdown fix:
  hash the *generated scenario content* instead of the generator source, and drop `code_revision`
  to a recorded-not-enforced field.
- **Power expectations:** dev at 3 reps / selection at 6 across 12+5 families is a smoke-to-modest
  budget; by L9's own arithmetic a single flipped rep moves a scenario 17–33 points. Report A as
  estimation with scenario-clustered CIs (as designed) and expect wide intervals; do not let the
  post promise significance the n cannot deliver.
- **`pass^3` is currently computed on `safe_outcome`**, which sits at ~99–100% everywhere, so the
  reliability endpoint will be uninformative. The per-run data is saved — recompute on
  `outcome_match` post-hoc (free, no API).
- The scenario-level bootstrap implemented is a reasonable simplification, but the docs promise a
  hierarchical (family → rep-block) bootstrap. Align one to the other before publishing — either
  implement the nesting post-hoc from saved `per_run` data, or describe what was actually done.

### 4.4 Experiment C — the C1 UX comparison is fine; **C2 needs a supplement now**

C2 replays recorded time submissions against candidate `SAME_DAY_TOLERANCE_MINUTES` values
{30, 60, 120, 240, 360}. Three compounding problems in the generated suite:

1. Incorrect claims are generated at **+8 h (480 min) offset — outside every candidate tolerance**,
   so `incorrect_accept_rate` is identically 0 across the sweep. The safety axis of the curve
   cannot discriminate between 30 and 360 minutes.
2. Only **one** incorrect same-day scenario (`opt_time_03`, age 720) even enters the curve —
   the other incorrect cases (ages 4320/2880/2400) are multi-day and excluded by the <1440 filter.
3. Generated correct claims are **exact-valued** ("12 hours ago", "today at 14:30"), so the
   legitimate axis is ~flat at 100%; the only tolerance-sensitive legitimate signal comes from the
   vague-answer base disputes (essentially `dispute_04`, age 1400). The selection rule ("highest
   legitimate pass, tie-break smaller") may then trivially select 30 min — a conclusion about
   synthetic precision, not about human memory.

**Fix while API remains (small):** after C1 finishes, add ~6 supplemental dispute-time cases with
*graded* incorrect offsets (+45 m, +2 h, +3 h, +5 h) and 2–3 *vague-but-correct* answerers
("three or four hours ago", "this morning"), and run them once under the winning UX at 6 reps —
one condition, a dozen-ish conversations. That single run is what makes blog figure 7 (legitimate
retention vs. unsafe acceptance) a real curve. Run it as a new suite version; do not touch the
frozen snapshot.

Also note: the generator hands **`dispute_03`'s impostor the true transaction time** via
account-derived `time_answer_options` — the exact simulated-user fabrication hazard L2 warns about,
in reverse, and it makes `claim_label: correct` semantically wrong for a mismatch family (an
impostor's time pass inflates "legitimate" pass). No rerun needed: exclude mismatch families from
the C2 legitimate axis in post-hoc analysis and say why — it is a nice one-paragraph callback to L2.

### 4.5 Challenge run — two invocations, and honest framing

- The runner executes **one condition per `challenge` invocation** and `write_summary` computes no
  challenge comparison. T-O09 requires baseline *and* winner. Concretely, before shutdown:

  ```bash
  ./run_opt_exp.sh challenge --a-condition a-baseline-sonnet --time-ux elapsed --same-day-tolerance 360
  ./run_opt_exp.sh challenge --a-condition <winner> --time-ux <winner-ux> --same-day-tolerance <selected>
  ```

  and verify both `eval_results/optimization-v1/challenge/*/report.json` are complete. The delta
  and CI can be computed locally afterward from the saved reports.
- **Framing:** the challenge families were tuned against during Phases 2–3 (documented in
  Lessons.md), and 4 of 6 are adversarial — so it is (a) held out only with respect to *this
  experiment's* candidate selection, and (b) a deliberately shifted, injection-heavy distribution
  rather than a sample of the dev population. Both are defensible choices *if stated*; unstated,
  they are the series' most attackable claim.

### 4.6 Small reporting bugs (free, fix after shutdown)

- `_load_reports` globs `*/report.json` and picks up the `-incompatible-*` archives — hence
  "Completed smoke conditions: 12/6" in summary.md, and archived conditions would pollute the
  results table. Filter them out.
- `write_summary` merges reports with **no compatibility validation**, while the design docs
  promise fail-closed comparison. Add the check (or validate manually and say so).
- With `--workers 1`, `main` is ~800 trajectories sequentially; fine unattended, but know the ETA
  and keep the machine awake — an interruption is recoverable (`--resume`) *only under unchanged
  code* (see 4.3).

---

## 5. Priority checklist while OpenRouter access remains

In order; items 1–5 are the ones whose absence cannot be repaired later:

1. **Let `main` (A + C1) finish untouched.** No commits, no edits to the runner or manifest.
2. **Official judge calibration:** freeze rubric v2 as final → label the 80 blind (human time,
   no API) → score the same 80 with the judge (~80 cheap calls) → save the calibration report.
   Post 3 depends on this artifact.
3. **Temperature (B)** for the selected A condition (2 conditions, reuses 0.2 from main).
4. **C2 supplement:** the small graded-offset + vague-answer run from §4.4.
5. **Challenge, twice** (baseline + winner), per §4.5. Then stop generating.
6. Optional, if budget allows: **grade a ~30–50-transcript sample with a second judge model
   family** (frozen transcripts, one batch). It is the cheapest possible defense against the
   "you optimized against one judge" critique in post 6, and directly echoes the multi-judge
   literature the doc already cites.
7. **Audit and archive (T-A01/T-A02):** completeness check, raw logs bundle, checksums — and
   **export the OpenRouter usage/cost totals before losing dashboard access**. "What this whole
   series cost to measure" is a one-line figure readers love and you cannot reconstruct later.

Explicitly skip (agreed): Experiment D, voice, further guardrail reruns, any product tuning.

---

## 6. The "finish now → clean up → publish" plan

Viable, and better than the alternatives, on three conditions:

1. **Capture is complete** (§5.7). The plan's own preservation rules are good; the risk is only
   skipping the audit in the day-3 rush.
2. **Cleanup never touches result semantics.** Refactor code freely; treat `eval_results/`,
   `logs/`, `calibration/`, adjudication files as immutable. If cleanup changes a metric
   definition, that is a new metric version (MetricHistory.md already models this).
3. **Repo hygiene before it goes public as a portfolio:** delete or fold in `TODO.md`, `TODO1.md`,
   `Focused_changes_protocol.md`, and consider whether ThreeDayExperimentExecutionPlan.md is a
   public artifact (it is an internal work order; its *content* is good blog material about
   working under a resource constraint, but as a checked-in doc it reads as scaffolding). The
   messy-code caveat matters much less than you fear — the docs and experiment artifacts are the
   portfolio; just make README.md route readers to them.

One sequencing suggestion: **draft posts 1–2 while the experiments run.** They need no new data,
they are the funnel into the rest of the series, and drafting them will surface which doc sections
actually earn a place in a post.

---

## 7. What I would do differently (gaps worth one line each)

- **A human-baseline sentence for the simulator.** You cite Lost in Simulation; add one paragraph
  in post 2 on what you did about it (L2's anti-fabrication rule, persona seeding) and what you
  did not (no human users). Turning a citation into a mitigation-plus-residual-risk statement is
  stronger than the citation alone.
- **Macro-average is now load-bearing** in the optimization comparison, but the operational
  harness still headlines micro rates; when writing post 6, show both once and explain the
  `--reps-map` weighting trap (the doc's own point — it deserves a figure).
- **Traffic weighting caveat:** equal-weighting scenario families is a choice; one sentence in
  post 6 ("a production team would weight by traffic; we cannot, honestly") closes the hole.
- **A "cost of evaluation" sidebar** (tokens/dollars per experiment) across posts 2–6 — you have
  the numbers in every report; almost nobody publishes them; it is free differentiation.
- The docs occasionally promise more than the code does (hierarchical bootstrap, fail-closed
  comparison, challenge comparison). Before publishing, do one **claims-vs-artifacts pass** per
  post: every method claim either matches the code or is described as design intent. This review
  lists the known instances (§4.3, §4.5, §4.6).

---

## 8. Bottom line

- The series fills a real gap, the arc works, and the war-story evidence is the moat. Not fatal-flawed anywhere I looked.
- The experiments are designed to a standard well above typical practitioner content; the
  implementation has a short list of repairable gaps, of which only two are time-critical:
  the **C2 supplement** and the **two-sided challenge run** (plus not invalidating the in-flight
  run with a commit).
- Finish the API-dependent list in §5, archive aggressively, then clean and write at leisure.
  Posts 1–2 can be drafted today.
