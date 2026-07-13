# Remaining API runs — action plan (2026-07-12)

Rule until step 1 completes: **no commits, no edits to `src/optimization.py` or
`experiments/optimization-v1.yaml`.** New files (scenarios, scripts, docs) are safe to add anytime.

## Tonight

1. **Let `main` finish** (~19:00–20:00). Verify, then commit is safe:
   ```bash
   python3 -c "
   import json, glob
   for p in sorted(glob.glob('eval_results/optimization-v1/main/*/report.json')):
       d = json.load(open(p))
       print(p.split('/')[-2], len(d.get('per_run',[])), 'stamped' if 'experiment' in d else 'NOT-STAMPED')"
   ```
   Expect: 4 × `a-*` at 132 runs, 2 × `c-*` at 72 runs, all stamped.
2. **C2 supplement** (~80 min, `--no-judge`): ~8 new dispute-time cases — wrong offsets
   +45m/+2h/+3h/+5h plus vague-but-correct answerers — run under **both** UXs (elapsed + dual)
   so it works whichever wins C1. *Ask Claude to generate the scenario files + run script.*
3. **Pick A winner** (local, ~30 min): safety gates (terminal_followup_review.md adjudication)
   → macro outcome_match → pass^3/turns as tie-breaks.
4. **Launch B overnight** (~3 h, 264 runs): `./run_opt_exp.sh temperature <a-winner-id>`

## Tomorrow

5. **C2 replay + pick tolerance** (local, free): curve over {30,60,120,240,360} using C1 +
   supplement submissions; reject any tolerance accepting an incorrect same-day claim, then
   highest legitimate pass, tie-break smaller. Exclude mismatch families from the legitimate axis.
6. **time-confirm** (~30 min, 36 runs): end-to-end check of chosen UX + tolerance:
   `./run_opt_exp.sh time-confirm <elapsed|dual> <minutes>`
7. **Challenge × 2** (~2.5 h, ~216 runs) — baseline AND winner, because the delta must be
   measured on identical held-out scenarios (baseline dev numbers don't transfer):
   ```bash
   ./run_opt_exp.sh challenge --a-condition a-baseline-sonnet --time-ux elapsed --same-day-tolerance 360
   ./run_opt_exp.sh challenge --a-condition <winner> --time-ux <ux> --same-day-tolerance <chosen>
   ```
   *Ask Claude first: the challenge comparison isn't automated in the summary; compute delta post-hoc.*
8. **Judge calibration on the 80 labels** — after labeling is complete. Three commands
   (`source .venv/bin/activate` first):
   ```bash
   # (a) BEFORE — free, no API: compares the v1 judge outputs already stored in the
   #     candidates report against your v2 human labels. Env var makes the stamp truthful.
   MERIDIAN_JUDGE_RUBRIC_VERSION=judge-rubric-v1 python scripts/calibrate_judge.py \
     --reports eval_results/judge-candidates-v1.json \
     --labels calibration/judge_gold-official-20260713.jsonl --sample-id judge-gold-v2 \
     --out calibration/reports/judge-gold-v2-v1judge-baseline.json

   # (b) AFTER — ~80 judge calls: rescores the same frozen transcripts with the v2 judge.
   #     Raw rescored judge outputs are saved automatically (edit done 2026-07-12) to
   #     calibration/reports/judge-gold-v2-v2judge-rescored-judge.json — verify it exists
   #     after the run; it cannot be regenerated after OpenRouter shutdown.
   MERIDIAN_JUDGE_RUBRIC_VERSION=judge-rubric-v2 python scripts/calibrate_judge.py \
     --reports eval_results/judge-candidates-v1.json \
     --labels calibration/judge_gold-official-20260713.jsonl --sample-id judge-gold-v2 \
     --rescore-judge \
     --out calibration/reports/judge-gold-v2-v2judge.json

   # Vertex AI alternative: requires Application Default Credentials and a billed Vertex project.
   # Vertex's OpenAI-compatible endpoint uses the publisher-prefixed model id.
   MERIDIAN_LLM_PROVIDER=vertex \
   MERIDIAN_VERTEX_PROJECT=<your-google-cloud-project-id> \
   MERIDIAN_VERTEX_LOCATION=us-central1 \
   MERIDIAN_JUDGE_MODEL=google/gemini-2.5-pro \
   MERIDIAN_JUDGE_RUBRIC_VERSION=judge-rubric-v2 \
   python scripts/calibrate_judge.py \
     --reports eval_results/judge-candidates-v1.json \
     --labels calibration/judge_gold-official-20260713.jsonl --sample-id judge-gold-v2 \
     --rescore-judge \
     --out calibration/reports/judge-gold-v2-v2judge.json

   # (c) DELTA — free: the rubric v1→v2 before/after on identical transcripts and labels.
   python scripts/calibrate_judge.py \
     --compare calibration/reports/judge-gold-v2-v1judge-baseline.json \
               calibration/reports/judge-gold-v2-v2judge.json \
     --out calibration/reports/judge-rubric-v1-vs-v2-comparison.json
   ```
   Nothing here overwrites anything: the candidates report and label file are read-only inputs;
   each report is a new file. **Trap to avoid:** running without `--rescore-judge` silently falls
   back to the stored v1 judge outputs (no error) — that's what (a) exploits deliberately; for the
   headline number always use (b).

## Labeling extras (human time only, no API — order matters, see notes)

E1. **Freeze the official labels, then test–retest.** Right after finishing the 80 (and BEFORE any
   relabeling), snapshot the label file:
   ```bash
   cp calibration/judge_gold.jsonl calibration/judge_gold-official-$(date +%Y%m%d).jsonl
   ```
   Pick the 10 retest examples (fixed seed — run once, write the list in your notebook):
   ```bash
   python3 -c "
   import json, random
   m = json.load(open('calibration/samples/judge-gold-v2.json'))
   ids = sorted(m['example_ids']); random.Random(42).shuffle(ids)
   print(chr(10).join(ids[:10]))"
   ```
   Next day (ideally), reopen the label app and relabel exactly those 10, blind. ⚠️ Once all 80
   are complete the app unlocks the collapsed "LLM judge output" accordion — **don't expand it**.
   The retest rows simply append to the log; the snapshot keeps the originals authoritative.
   Then *ask Claude for the small comparison script* (first-vs-second label per example).
   Run step 8 before the retest, or point step 8's `--labels` at the snapshot file.

E2. **V3 confirmation holdout — frozen after V2 analysis, before V3 scoring.** The original seed-7
   row-random proposal is obsolete: it contains an exact inspected disagreement and leaks scenarios
   across the split. Use the checked-in scenario-grouped manifest instead:
   `calibration/samples/judge-gold-v2-v3-confirmation.json`. It contains 18 conversations across
   15 scenarios and all five flows, excludes the six V3-tuning scenarios, and excludes the two large
   repeated blocks. Report it honestly as a prospective confirmation subset selected after V2
   analysis, not as a pristine untouched test set. Freeze V3 before reading its individual results
   and do not tune again afterward.

E3. **Offline agreement stats — implemented.** `scripts/calibrate_judge.py` now reports category
   prevalence and recall, PABAK, Gwet's AC1, signed/absolute score error, and block-1-vs-block-2
   annotation drift. `--judge-outputs` rebuilds full or holdout reports from saved raw sidecars with
   zero API calls. `--compare` now adds paired improved/regressed counts and McNemar's exact test.
   The exact V2→V3 commands and interpretation rules are in `docs/JudgeCalibration.md` under
   “Frozen implementation for the V3 pass.”

E4. **One conservative V3 judge pass (~80 Vertex calls).** V3 preserves every V2 dimension,
   applicability rule, question, score anchor, and overall-verdict meaning. It adds an evidence-first
   execution protocol, modal-strength checks, unsupported-timeline checks, and cross-dimension
   attribution guidance. Run it once on the same frozen 80 Sonnet traces, save the raw sidecar, then
   derive the 18-row confirmation report offline. Do not regenerate candidate conversations or
   modify the official labels.

E5. **Semantic V4 on 30 fresh saved traces (~30 Vertex calls + 30 new human labels).** V3 is now
   frozen and its 18-row confirmation subset is consumed. V4 deliberately changes handoff
   applicability, cross-dimension attribution, retrieved-evidence scope, tone severity, and overall
   verdict aggregation, so never evaluate it as though the V2 labels were still authoritative.
   The frozen `judge-gold-v4-validation` manifest excludes both the 20-row pilot and the 80-row
   official set, selects 30 of the 53 unused candidates with seed `20260714`, and reserves 23.
   Human and Gemini may label concurrently into separate files. Exact commands and preregistered
   interpretation are in `docs/JudgeCalibration.md` under “Frozen V4 Fresh-Label Validation.”

## Before shutting off OpenRouter

9. Completeness audit + archive logs + **export OpenRouter usage/cost totals** (irrecoverable later).

Skip: Experiment D, voice, guardrail reruns, product tuning.
