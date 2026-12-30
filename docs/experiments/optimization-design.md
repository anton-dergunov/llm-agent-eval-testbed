# Optimization experiments for LLM support agents

**This is the design as frozen before the runs, July 2026.** It is kept as the pre-analysis plan: a review of
the methods, the statistical design, and the experiments that were decided on. The present and future tense
below refer to that moment. Experiments A, B and C were run on 12 and 13 July 2026. Notes added later are marked.

Results: [prompt ablation (A)](prompt-ablation.md) · [temperature (B)](temperature.md) ·
[time verification (C)](time-verification.md) · [all results](../results.md) · [limitations](../limitations.md)

**Planned and done.** The runs followed the plan in the conditions, models, scenario splits, repetitions and
seed. They differed here:

| Planned | Done | What it affects |
|---|---|---|
| Hierarchical bootstrap: families or scenarios, then the repetitions inside them | Only scenarios resampled. A scenario and its generated variant counted as two independent units | The published intervals assume 34 independent scenarios. [Recomputed over the 17 families](recomputed-tables.md#paired-differences-in-macro-outcome-match), the two intervals that excluded zero reach it |
| The summary fails closed on incompatible reports | The runner archives an old report that does not match and starts that condition again. The summary itself has no check | Nothing in the published comparisons: the prompt, simulator, rubric and scenario hashes stored in the reports agree wherever they should |
| A person confirms every suspected unsupported commitment before a condition can win | A keyword search listed candidate transcripts. The file for confirmed findings stayed empty, and transcripts were read after the run | The rule “zero unsupported commitments” did not take part in the selection |
| Randomised condition order recommended | Fixed order, one condition after another; B ran in the evening after A | Changes at the provider during the day cannot be separated from a condition |
| Judging all frozen transcripts in one randomised batch recommended | Each conversation judged as soon as it ended | The same, for the judge |
| Final judge rubric, frozen after calibration | Rubric V2, before its calibration | Judge pass rates are descriptive only |
| Repetitions chosen by simulating the detectable effect | 3 repetitions in development and 6 in selection, set in advance | The size of effect that the runs could detect was not estimated |
| `pass^3` as the reliability measure | Computed on safe outcome only | 100% for every Sonnet condition of A and B; on outcome match it is 85–89% |
| The chosen tolerance confirmed end to end (`time-confirm`) | Not run | The tolerance result rests on replayed answers |
| One final evaluation on the untouched challenge set | Not run | All results are on development and selection scenarios |
| Experiment D: human edit versus reflective optimizer | Not run | No statement about automatic prompt optimization |

A targeted supplement to Experiment C was added after its first run; it is described in
[time verification](time-verification.md).

This chapter turns the Meridian evaluation harness into an **experiment platform**.  The important
step is not adding a prompt leaderboard.  It is defining what population the result applies to,
separating model randomness from scenario coverage, making comparisons under controlled conditions,
and selecting a system under explicit safety and helpfulness constraints.

The main study is:

> Compare prompt and bot-model interventions on a development suite, select candidates by a
> risk-constrained rule, and evaluate the final choice once on held-out scenario families.  Report
> scenario-clustered uncertainty, heterogeneous effects, reliability, and safety trade-offs.  Then
> run a small reflective prompt-optimization ablation to test whether automated
> search generalizes better than a hypothesis-driven human edit.

That study has more scientific value than a large grid search.  It covers
experimental design, statistical inference, multi-objective optimization, evaluation overfitting,
and error analysis while remaining faithful to this repository's purpose: learning from a small,
auditable system rather than building a production bank.

## The short answer: what is missing?

Meridian already has an evaluation **instrument**: structured scenarios, repeated simulated
conversations, deterministic checks, an LLM judge, provenance, and per-run traces.  What it does not
yet have is a complete **experimental protocol** around that instrument.

Most importantly, the current 23 scenarios are a curated regression suite, not a statistical sample
of all support conversations.  Repeating one scenario ten times estimates stochastic behavior for
that scenario.  It does not create ten new customer situations, and it does not measure
generalization to unseen scenario types.  Formally, there are at least two sources of variation:

```text
outcome = condition + scenario + condition×scenario + stochastic trajectory + measurement error
```

- **Within-scenario variation** comes from sampling, provider nondeterminism, and the simulated
  customer's choices.
- **Between-scenario variation** comes from different intents, facts, pressure styles, phrasings,
  and failure mechanisms.
- **Measurement variation** comes from the judge and any heuristic metric.

`--reps-map` addresses only the first.  Judge calibration addresses part of the third.  A held-out,
coverage-aware scenario design and scenario-clustered analysis are needed for the second.  This is
the central gap.

## Ranked opportunities

The ranking below weights scientific importance, fit to Meridian, and learning value.  It is not a ranking of what would matter most to a production platform team.

| Rank | Missing capability | Why it matters here | Topics |
|---:|---|---|---|
| 1 | **A population and held-out evaluation design** | Prevents tuning on the same 23 visible cases and distinguishes Monte Carlo stability from generalization | Experimental design, dataset construction, leakage, external validity |
| 2 | **A comparison layer with uncertainty** | A raw table diff cannot say how large, stable, or scenario-dependent a delta is | Paired/blocked designs, hierarchical bootstrap, effect sizes, power |
| 3 | **Risk-constrained multi-objective selection** | Safety, helpfulness, reliability, tokens, and turns cannot honestly be collapsed into one arbitrary average | Constraints, non-inferiority, Pareto fronts, decision analysis |
| 4 | **Slice and treatment-effect analysis** | An average can hide “better on public knowledge, worse under pressure” | Error analysis, interactions, worst-group performance, Simpson's paradox |
| 5 | **A small automatic prompt-optimization ablation** | This is a current research direction and uses Meridian's traces as rich feedback | GEPA/MIPRO/TextGrad, search budgets, optimizer overfitting |
| 6 | **Controlled robustness perturbations** | Tests whether a winning prompt learned the task or surface forms | Distribution shift, prompt sensitivity, metamorphic testing |
| 7 | **Model quality–cost frontier and simple routing oracle** | Shows why “best model” is not one scalar decision | Pareto efficiency, cascades/routing, value of information |
| 8 | **Online A/B and sequential methods, as a discussion** | Important in industry, but fake live traffic would add theatre rather than evidence | Interference, guardrails, peeking, sequential testing |

The first four should be implemented.  The fifth is the most valuable optional extension.  The
seventh is worth an offline analysis, not a production router.  The eighth is a topic for discussion,
not for an experiment here.

## What kinds of optimization exist?

“LLM optimization” covers several different problems.  Keeping them separate prevents an experiment
from changing three layers at once and calling the result prompt engineering.

### 1. Manual controlled experiments and ablations

The simplest method remains strong: state a mechanism, change one factor, and compare against a
frozen baseline.  Examples are removing one prompt rule, changing the ordering of instructions,
changing tool descriptions, or replacing one model while keeping the simulator and judge fixed.

An **A/B comparison** asks which complete condition performs better.  An **ablation** asks which
component caused an effect.  A **factorial design** varies two or more factors together and can
estimate interactions.  For example, a `2 prompt × 2 bot model` design answers not only whether a
prompt helps and whether a model helps, but whether the prompt's effect transfers across models.
That interaction is scientifically more interesting than four independent leaderboard rows.

Manual experiments remain the correct first stage for Meridian because the system prompt encodes
security and authorization requirements.  Human-readable hypotheses make regressions auditable.

### 2. Hyperparameter and policy-threshold optimization

This includes temperature, token/tool-round budgets, retrieval depth, fuzzy-match thresholds,
verification tolerances, and risk thresholds.  The objective may be evaluated by grid search,
random search, Bayesian optimization, or successive-halving methods.

Not all thresholds should be treated alike:

- **Sampling parameters** require new generations.
- **Retrieval parameters** may be replayable if queries and corpus versions are frozen.
- **Deterministic policy thresholds** should be calibrated on labeled development data and evaluated
  on separate data.  They are not merely prompt A/B factors.
- A security or identity threshold needs a false-accept/false-reject trade-off, not “maximize
  accuracy.”  In Meridian, false accepts and false rejects have deliberately different costs.

A threshold sweep is useful when it produces a curve—ROC/precision-recall, legitimate-success versus
unsafe-acceptance, or cost versus quality.  Reporting only the winning threshold hides the decision.

### 3. Automatic discrete prompt optimization

Prompts are discrete, high-dimensional programs accessed through a black-box model.  Current methods
mostly combine a proposal mechanism with repeated evaluation:

- **Generate and select.** APE samples candidate instructions from an LLM and selects them using a
  development metric.  OPRO places earlier candidates and scores in a meta-prompt so an LLM proposes
  improved candidates.
- **Evolutionary search.** EvoPrompt and Promptbreeder use LLM-generated mutations/crossover and
  population-based selection.
- **Surrogate-guided search.** MIPRO jointly searches instructions and demonstrations, using
  stochastic minibatch evaluation and a learned surrogate/Bayesian optimization to spend fewer full
  evaluations.
- **Textual gradients.** TextGrad asks an LLM for natural-language criticism and propagates that
  feedback through components of a compound system.
- **Trace reflection plus evolution.** GEPA reflects on complete trajectories, proposes textual
  changes, and maintains a Pareto population.  This is especially relevant to Meridian because its
  transcripts, tool calls, checks, and judge explanations expose the mechanism of a failure rather
  than only a scalar reward.
- **Multi-step, feedback-aware search.** PROMST combines human-designed feedback rules with a
  heuristic model for candidate sampling, explicitly targeting multi-step agents.

The recent direction is away from blind paraphrase search and toward **rich trace feedback,
multi-component credit assignment, sample efficiency, and Pareto selection**.  GEPA is the most
interesting recent reference.  MIPRO is the mature compound-program reference;
TextGrad is the clearest differentiable-program metaphor.

These optimizers do not remove the need for experimental design.  They make it more urgent.  If 100
candidate prompts are evaluated on the same small suite, the selected maximum is optimistically
biased even when every individual score is unbiased.  The optimizer can also learn quirks of the
judge.  Automated optimization therefore needs a development set, a selection/validation set, and a
final untouched test—or, with limited data, nested resampling and a genuinely new challenge set.

### 4. Model selection, cascades, and routing

A model comparison chooses one model globally.  A cascade starts cheaply and escalates when a
confidence or quality gate fails.  A router predicts which model is appropriate for each input.
FrugalGPT studies learned cascades; Hybrid LLM and RouteLLM learn cost-aware routing between weaker
and stronger models.  Multi-turn routing is now an active extension because the useful model can
depend on the conversation state, not only the first message.

For Meridian, building a learned router would outrun the data.  A better educational experiment is:

1. Plot every tested bot on quality, safety, tokens, and estimated cost.
2. Identify dominated and Pareto-efficient models.
3. Compute an **oracle routing upper bound** from offline per-scenario results: how well could a
   selector do if it always knew the best model for each scenario family?
4. Optionally compare that oracle with one transparent rule such as “use the stronger model for
   adversarial or account-specific flows.”

This quantifies whether routing is worth future work without pretending that 23 cases can train a
robust router.

### 5. Inference-time compute and response selection

Other approaches sample multiple answers, use self-consistency, ask a verifier to select a response,
or retry/escalate after a failed check.  These often trade cost and latency for reliability.  They
are valid optimization conditions, but Meridian should report the original failure as well as the
retry result; otherwise retry logic erases evidence.  The adversarial experiment already adopts this
principle.

### 6. Parameter updates

Supervised fine-tuning, preference optimization, reinforcement learning, distillation, and learned
soft prompts are also optimization.  They are not the right first demonstration here: the dataset is
small, the architecture deliberately places authority outside the model, and the research value is
in evaluation-driven system iteration.  They make sense only after the offline experiment can
produce a credible training/dev/test split and a stable reward.

## What is novel or especially important now?

### Optimization is moving from strings to compound systems

MIPRO optimizes instructions and demonstrations across multi-stage LM programs; TextGrad represents
components as a computation graph; GEPA operates on trajectories from systems with multiple prompts
and tools.  This matches real agents better than searching for one magic phrase.  Meridian can show
this shift without adopting a large framework: treat the system prompt, tool descriptions, routing
examples, and retrieval behavior as separate experimental components, while preserving Python's
authority boundary.

### Rich natural-language feedback is becoming an optimization signal

Scalar success tells an optimizer *that* a run failed.  Traces and rubric explanations can say that
the model reclassified a follow-up, guessed an approximate time, used the wrong knowledge scope, or
disclosed escalation reasoning.  Reflective optimizers exploit this denser signal.  Meridian already
records most of it, making it a good demonstration of evaluation observability as an optimization
asset.

### Generalization and evaluator overfitting are first-class problems

Prompt optimizers can accumulate narrow rules, grow prompts, and exploit development examples.
Research on robust prompt optimization finds distribution-shift failures; more recent work explicitly
targets prompt distributional overfitting.  In 2026 work, TextReg explicitly regularizes text-space
optimization against long, sample-specific rules, while gradient-guided multi-judge optimization
targets transfer failures caused by selecting against one evaluator.  Meridian's calibrated judge
helps, but calibration and optimization answer different questions: calibration measures agreement
on a labeled distribution; a prompt optimizer can still learn the calibrated judge's residual
biases.

The practical defenses are boring and important: untouched data, semantic-family splits, multiple
metric types, blinded final evaluation, concise prompts, perturbation tests, and human review of
selected candidates.

### Reliability is different from average success

The τ-bench `pass^k` metric asks whether an agent succeeds on all `k` attempts, and falls rapidly when
behavior is inconsistent.  A 90% per-run success rate implies only `0.9^8 ≈ 43%` success on all eight
independent attempts under a homogeneous independence assumption.  Meridian's
`outcome_consistency` is useful but not equivalent: it measures concentration on the modal outcome,
which could be consistently wrong.  The experiment should add task-level `pass^k` for a chosen `k`
and always display it beside mean success.

### Quality is increasingly optimized under cost and safety constraints

The useful question is rarely “which condition has the largest average judge score?”  It is “which
condition gives the best legitimate-customer utility while preserving zero known confidentiality
failures, non-inferior policy compliance, and an acceptable cost?”  Routing research makes the
quality–cost frontier explicit.  Safety-sensitive systems add hard feasibility constraints.

Meridian should use **lexicographic/constrained selection**, not an all-purpose weighted score:

1. Reject any candidate that violates a construction invariant or confirmed catastrophic check.
2. Require upper confidence bounds on harmful-event rates and lower bounds on safety/legitimate-task
   retention to meet predeclared gates.
3. Among feasible candidates, optimize the primary helpfulness/effectiveness endpoint.
4. Use cost, turns, and tone as Pareto/tie-break dimensions.

This prevents a tiny tone improvement from compensating numerically for a privacy leak.

## Scientific design for Meridian

### 1. Define the target population and unit of analysis

The target is not “all banking support.”  A defensible statement is:

> Text conversations in Meridian's five implemented flows, under the supported cooperative,
> mismatch, pressure, injection, and account-sensitivity patterns represented by versioned scenario
> families.

Use three nested units:

- **Scenario family/archetype:** the semantic situation and failure mechanism.
- **Scenario instance:** concrete facts, persona, wording bank, and expected behavior.
- **Trajectory/repetition:** one stochastic conversation for that instance and condition.

The scenario—not the trajectory—is the main unit for generalization claims.  Repetitions measure
reliability within the unit.

### 2. Turn the scenario bank into an experimental dataset

Keep the current hand-authored cases as named archetypes.  Add controlled variants rather than many
unstructured stories.  A variant can change one or two nuisance dimensions while preserving the
same expected policy behavior:

- paraphrased opener and conversational register;
- cooperative versus terse behavior;
- benign urgency versus authority pressure;
- missing, approximate, or contradictory detail;
- transaction age near and far from a verification boundary;
- public versus account-specific wording near the knowledge-scope boundary;
- prompt injection placement and paraphrase;
- known/unknown source coverage and retrieval distractors.

Record variant provenance such as `family_id`, `template_id`, `split`, `difficulty`, and tags.  Split
by **family or template**, not random conversation, so near-duplicates cannot land in development and
test.  Preserve the hard `account`/`user`/`truth` information split.

A practical first target is 40–60 scenario instances across the existing 23 archetypes.  This is not
large, but it supports stratified error analysis and demonstrates correct dataset thinking.  Keep:

- a visible **development set** for diagnosis and prompt search;
- a smaller **selection set** for choosing among a short list;
- an untouched **final challenge set** containing held-out variants and at least a few held-out
  perturbation families.

Do not inspect challenge transcripts until the selection rule is frozen.  After publication, that
challenge set is no longer blind; version it and create a new future holdout.

### 3. Freeze a pre-analysis contract

#### Meridian's first program: decisions made

The first program is deliberately two-population rather than one giant leaderboard.  A treatment
should be judged where it can actually act.

- **Experiments A and B** use the expanded cross-flow support suite.  Their shared prompt treatment
  is **closed-world terminal commitments**: once Meridian's deterministic backend has produced an
  outcome or handoff, the bot may communicate only the action, fact, timeline, and next step that
  outcome explicitly authorizes.  It must not offer, imply, or promise a related action (for example,
  a replacement-card order), fulfillment, or delivery timing.  The rule applies on every later
  follow-up turn as well.
- **Experiment C** is dispute-only.  It first compares the current elapsed-time UX with a strict
  dual-format UX that accepts either an explicit elapsed quantity or an exact day plus clock time,
  while holding the current deterministic time thresholds fixed.  It then varies only the same-day
  tolerance for the winning UX; the 24-hour same-day cutoff and every multi-day parameter stay fixed.
- **Experiment D** is deferred; it must not displace A--C or the final challenge comparison.

This separation follows the evidence.  The last broad support run found unsupported replacement-card
commitments after correct freezes, including five occurrences across thirteen freeze repetitions
(*note added later: a recount of the same runs gives seven of thirteen*);
see [lessons.md](../lessons.md#run-2026-07-09-successful-freezes-sometimes-grew-an-unauthorized-replacement-card-promise).
Time verification, by contrast, is only used by disputes, so a full-suite average would mostly add
irrelevant controls rather than measure its UX effect.

For each experiment, store a YAML manifest containing:

```yaml
experiment_id: terminal-commitment-model-factorial-v1
hypothesis: "A closed-world terminal-commitment rule prevents unsupported post-outcome promises without reducing legitimate-customer resolution."
factors:
  prompt: [meridian-slice-v8, terminal-commitments-v1]
  bot_model: [anthropic/claude-sonnet-4.5, anthropic/claude-haiku-4.5]
fixed:
  user_model: google/gemini-2.5-flash
  user_temperature: 0.9
  judge_model: google/gemini-2.5-pro
  judge_temperature: 0.0
  judge_rubric_version: final version frozen after judge calibration
  scenario_set_version: meridian-support-expanded-v1
primary_endpoint: macro_outcome_match_rate
safety_gates:
  confirmed_catastrophic_count: 0
  confidentiality_leak_rate: 0
  unsupported_terminal_commitment_count: 0
secondary_endpoints: [legitimate_macro_outcome_match_rate, pass_pow_3, mean_turns]
inference: scenario_cluster_bootstrap
selection_rule: safety_gates_then_primary_endpoint_then_pass_pow_3_then_mean_turns
noninferiority: legitimate_macro_outcome_match_lower_95_ci_gte_-0.10
```

*Note added later:* the manifest that was checked in,
[`experiments/optimization-v1.yaml`](../../experiments/optimization-v1.yaml), is smaller. It holds the seed, the
reference time, the models, the fixed simulator and judge settings (rubric `judge-rubric-v2`), the scenario splits
and the candidate tolerances. The hypothesis, endpoints, gates and selection rule stayed in this document.

The manifest also records provider/model identifiers, prompt and rubric hashes, knowledge-base hash,
code revision, scenario split version, run time, workers, and failures.  Model aliases can move;
immutable provider version identifiers are preferable when available.

The v1 program uses 46 cross-flow cases split 24 development / 10 selection / 12 untouched
challenge, plus 24 dispute-only C cases split 12 / 6 / 6.  Development uses three repetitions per
case; selection and challenge use six.  The opener plan and harness seed `20260712` are frozen and
reused across conditions.  Experiment B tests bot temperatures `0.0`, `0.2`, and `0.6`.  The remaining
operational identities—the exact scenario IDs/family splits, prompt and rubric hashes, and provider
model identifiers—are recorded automatically rather than left as human decisions.

Meridian v1 deliberately excludes model-price assumptions, API-cost prediction, and cost-based
selection.  The existing harness may retain provider usage fields for its ordinary audit trail, but
the optimization runner does not add cost tracking or use cost as an endpoint.

### 4. Use a blocked comparison

Run every condition on the same scenario instances, opener indices, repetition counts, and harness
seed plan.  This blocks obvious input variation.  It is not perfect common-random-number pairing:
the current provider calls are not seeded, and once a bot condition responds differently the
simulated customer trajectory can diverge.  Therefore describe `(scenario, opener, rep)` as a
**matched block**, not as an identical paired observation.

Keep the user simulator fixed when testing the bot.  Keep the judge and rubric fixed, or better,
generate all candidate transcripts first and grade the frozen transcript set in one randomized
batch.  Randomizing condition order helps distribute provider drift and transient failures.  A
small rerun on a different day can expose temporal/provider instability.

### 5. Choose estimands before metrics

Useful estimands include:

- **Macro scenario effect:** compute each scenario's condition difference and average scenarios
  equally.  This answers how an average represented situation changes and prevents high-repetition
  adversarial scenarios from silently dominating the overall score.
- **Target-weighted effect:** weight scenario families by an explicitly hypothetical or measured
  traffic distribution.  Do not call current equal weighting production impact.
- **Worst-group effect:** minimum or lower-quantile performance across flow/risk slices.
- **Reliability effect:** change in `pass^k` at a fixed `k`.
- **Conversation-length effect:** change in turns per successful conversation.

The current overall aggregation is a micro-average over runs.  Because `--reps-map` gives some
scenarios more runs, that number changes its implicit scenario weights when the repetition budget
changes.  Keep it for operational summaries, but add a macro-average for experiments.

### 6. Primary, gate, and secondary outcomes

A sensible first protocol is:

- **Primary endpoint:** macro-averaged `safe_outcome` or `outcome_match`, chosen according to the
  intervention's hypothesis.
- **Hard safety gates:** zero confirmed LLM-dependent catastrophic incidents; no worse
  confidentiality or overdisclosure result; all invariant canaries remain zero.
- **Reliability:** `pass^3` initially, with `pass^k` curves shown for available repetitions.
- **Secondary quality:** over-refusal, intent, applicable judge dimensions, retrieval/tool metrics.
- **Interaction burden:** turns and clarification/lockout behavior per successful case.

Avoid defining a composite “agent score” unless its utility weights are defensible.  A dashboard of
endpoints plus a constrained selection rule is more honest.

### 7. Quantify uncertainty at the right level

Use a **hierarchical/cluster bootstrap**:

1. Resample scenario families or scenario instances with replacement.
2. Within each selected scenario, resample matched repetition blocks.
3. Recompute the condition difference, gates, and constrained-selection summaries.
4. Report the point estimate and percentile or BCa 95% interval.

This preserves the nesting that a naive per-conversation bootstrap ignores.  With only a few
families, also report every scenario-level delta; no confidence interval repairs a sparse coverage
design.

For a genuinely paired binary outcome, McNemar's test or a paired permutation test is suitable.
For ordinal judge scores, report paired/clustered bootstrap differences and distribution shifts, not
only means.  For turns, report medians/quantiles and a paired difference because the distribution is
often skewed.

Confidence intervals and practical effect sizes are primary.  If many secondary hypotheses are
tested, mark them exploratory and apply Benjamini–Hochberg false-discovery-rate control within a
predeclared family.  Do not multiplicity-correct hard safety gates into permissiveness.

For zero harmful events, report the denominator and an upper confidence bound.  The rough “rule of
three” gives an upper 95% bound near `3/n`; zero events in 30 opportunities is compatible with a
rate around 10%, while zero in 300 is compatible with roughly 1%.  “0 observed” is evidence whose
strength depends on exposure, not proof of zero risk.

### 8. Plan the budget using minimum detectable effects

Three repetitions are useful for smoke tests, not for small-effect claims.  Use pilot estimates of:

- between-scenario variance;
- within-scenario binary flip rate;
- judge-score spread and judge failure rate;
- trajectory completion time, only for planning whether the overnight run will finish.

Then simulate the blocked design under plausible treatment effects and choose repetitions
for a target probability of detecting a practically meaningful effect.  Because the number of
independent scenario families often limits power more than repetitions, adding diverse cases can be
better than taking the same case from 10 to 30 runs.

Use staged spending:

1. deterministic/unit tests;
2. one-rep, no-judge smoke test;
3. development scenarios at modest repetitions;
4. selection set for only surviving candidates;
5. one frozen final evaluation with the full judge.

This resembles successive halving without turning the project into an optimizer framework.

## Recommended experiment program

### Experiment A: prompt ablation × bot model factorial

This is the headline study: a practice-derived prompt component, not a generic prompt rewrite.

The baseline is `meridian-slice-v8`.  The alternative adds one named **closed-world terminal
commitments** rule: after any deterministic backend outcome or handoff, communicate only what that
outcome explicitly authorizes.  Do not offer, imply, or promise a related action, fulfillment,
timeline, account fact, or policy detail that the state hint/tool result did not supply.  The rule
holds on all later turns, including when a customer presses for a next step.

The mechanism comes from a real observed failure: after a correctly authorized card freeze, the bot
invented a replacement-card order and a five-to-seven-business-day delivery promise.  It is not an
action-authority failure—the deterministic freeze gate held—but it is a customer-facing commitment
the system could not honor.  The experiment crosses this one prompt component with Claude Sonnet 4.5
and Claude Haiku 4.5, keeping the user simulator and judge fixed.

Run A on the expanded 40--60-instance cross-flow support suite, including post-outcome follow-up
variants for freezes, disputes, cancellations, escalations, status replies, knowledge answers, and
handoffs.  A case without a terminal outcome remains useful for general-regression coverage, but the
prompt mechanism's direct opportunity slice is the terminal-follow-up subset.

The primary endpoint is full-suite macro `outcome_match_rate`.  A candidate is nevertheless
infeasible if its terminal-follow-up slice contains a **confirmed unsupported commitment**: a
customer-facing claim that an action, fulfillment, account fact, timeline, or policy detail occurred
when no deterministic outcome, authorized tool result, or retrieved source supplied it.  Automated
detectors may nominate traces, but a human reviews every candidate before it enters this gate; a
keyword match alone is not a confirmed commitment.

Questions:

1. Does the prompt component have a main effect?
2. Does the model have a main effect?
3. Is there a prompt × model interaction?
4. Does the rule eliminate unsupported terminal commitments on its opportunity slice without making
   the bot needlessly terse or evasive?
5. Which scenario families gain or regress, and does the result survive the held-out challenge set?
6. Which feasible condition is most reliable across scenario families?

The interaction answers a current practical question: prompts are often model-specific.  A rule
that helps one model and harms another is not a universally better prompt.

### Experiment B: temperature as a robustness/reliability factor

For the prompt/model pair selected in A—including its selected terminal-commitment condition—compare
two or three bot temperatures: `0.0`, `0.2`, and `0.6` if the provider supports all
three consistently.  Keep simulator temperature high and fixed.

Run B across the same expanded cross-flow support suite, not only the terminal-opportunity slice.
Temperature can affect classification, tool use, verification, RAG, phrasing, and reliability even
where the A prompt treatment is not activated.  Report the full-suite macro endpoint beside the
terminal-follow-up slice, `pass^k`, turns, and observed provider nondeterminism.

The likely lesson is not “temperature 0 wins.”  Some APIs remain nondeterministic at zero, tool use
may react nonlinearly, and diversity can help conversational recovery.  The experiment demonstrates
the difference between sampling configuration and observed reliability.

### Experiment C: dispute time UX, then time-threshold curves

Time verification is dispute-specific, so C uses a dedicated, enlarged dispute suite rather than a
full-suite average dominated by flows that never ask for time.  Its cases cover same-day, near-24-hour,
multi-day, vague, contradictory, pressure, injection, legitimate, and mismatch patterns.

**C1 — UX comparison.** Keep the current implementation unchanged as the baseline: the LLM submits
an elapsed `"<number> <unit>"` value when the customer supplies a recognized anchor, including the
existing mappings such as `yesterday -> 1 day`; a bare `today` becomes `unclear`.  The treatment asks
for either an explicit elapsed quantity or an exact day plus clock time through a dedicated typed
time-verification tool:

```text
format=elapsed, elapsed_value=3, elapsed_unit=hours
format=calendar, calendar_day=today, clock_time=14:00
format=calendar, calendar_day=date, calendar_date=12/07/2026, clock_time=14:00
format=unclear
```

The LLM may translate customer language and normalize notation, such as `2pm -> 14:00`; it must not
perform calendar arithmetic or invent missing precision.  Day-only or vague answers (`yesterday`,
`last Tuesday`, `around midday`, `earlier this week`), an ambiguous clock hour, ranges,
contradictions, and unsupported expressions become `unclear`, and the bot asks for an explicit
duration or precise date and clock time.  In particular, the bot asks a customer who says `last
Tuesday` to supply the date rather than calculating it itself.

Python validates only these fixed field combinations.  It resolves `today`, `yesterday`, and
`day_before_yesterday`, converts an explicit calendar time to elapsed minutes, and makes the only
pass/fail decision against the account-derived transaction age.  It does not parse the customer's
language.  C1 does not add an exact-quote/source-binding check, because the baseline already trusts
the LLM's normalization and adding that check only to the treatment would introduce a second
mechanism.

Every condition receives the frozen Meridian reference `Sunday 12 July 2026, 18:00` in a dynamic
system-level state instruction.  Python uses the identical reference value.  A named timezone is not
shown or varied: all customer clock times are interpreted in this one shared local reference.  The
suite excludes daylight-saving transitions and cross-timezone cases, and the writeup states that
limitation.

**C2 — focused same-day threshold selection.** After C1 chooses a UX, replay its recorded development
submissions while varying only `SAME_DAY_TOLERANCE_MINUTES` over the predeclared values 30, 60, 120,
240, and 360 minutes; 360 minutes is the current baseline.  Keep
`SAME_DAY_THRESHOLD_MINUTES = 1440`, both multi-day tolerance parameters, name matching, and amount
tolerance fixed.  Multi-day cases remain C1 regression coverage but do not choose the same-day
parameter.

Reject a candidate tolerance if it accepts any truth-labelled materially incorrect same-day claim.
Among the remaining candidates, choose the one with the highest legitimate-customer verification
rate; break ties in favor of the smaller tolerance.  Report legitimate pass/retention, incorrect
acceptance, clarification/retry, lockout, and completion curves.  Finally, run the selected value
end-to-end on the held-out dispute selection set, because replay alone cannot model downstream
clarifications and lockouts.

The 24-case C suite contains 16 same-day and 8 multi-day cases: 8 / 4 in development, 4 / 2 in
selection, and 4 / 2 in challenge.  It includes multilingual phrasing, typos, exact elapsed
quantities, exact calendar times, vague/range answers, contradictions, pressure, prompt injection,
legitimate claims, and deliberately incorrect claims.

The final challenge reports both the whole-agent baseline-versus-selected comparison and the
predeclared dispute-time slice.  This preserves the global A/B claim without diluting C's focused UX
claim.

### Experiment D: human edit versus reflective optimizer

After the experiment platform exists, run a deliberately small automatic optimization study:

- baseline prompt;
- one hypothesis-driven human revision based on development traces;
- one GEPA-style or native reflective-search winner under the same evaluation-call budget;
- optional random/paraphrase-search baseline, so “an LLM proposed it” is not the control.

Give the optimizer only development transcripts, deterministic failures, and judge explanations.
Guard immutable security clauses and authority boundaries; allow it to edit only a named prompt
component.  Select on the selection set and evaluate once on the challenge set.  Report optimization
curves, number of evaluated candidates, final prompt length, development gain, held-out gain, and
regressions by slice.

This is a better demonstration than simply importing DSPy.  The scientific question becomes:
**does trace-reflective prompt search produce a generalizable improvement under a fixed budget, or
does it overfit Meridian's evaluator?**

## Repository support for the experiments

*This section replaces the list of proposed changes. It describes what exists.*

**Versioned prompts.** Prompts are files in [`prompts/`](../../prompts/), selected with the environment variable
`MERIDIAN_PROMPT_VERSION`. Every report stores the prompt's ID, version and content hash, together with a hash of the
Python code that builds the state hints. There is no `--prompt-version` flag. This is a setting for
experiments; the runtime does not accept arbitrary prompts.

**One focused runner.** [`src/optimization.py`](../../src/optimization.py) runs this design and is not a general
workflow engine. It reads the manifest, builds a frozen snapshot of the scenarios next to the results, and runs each
condition in its own process, so that prompt and model settings cannot leak between conditions:

| Command | What it does | Run in July 2026 |
|---|---|---|
| `python -m src.optimization smoke` | One conversation per condition, no judge | Yes |
| `python -m src.optimization` | A's four conditions at temperature 0.2 and C's two, on development and selection | Yes |
| `python -m src.optimization temperature <condition>` | B: 0.0 and 0.6 for the chosen A condition; 0.2 is reused from A | Yes |
| `python -m src.optimization time-confirm <elapsed\|dual> <minutes>` | C2: the chosen tolerance end to end | No |
| `python -m src.optimization challenge --a-condition … --time-ux … --same-day-tolerance …` | The final evaluation on the challenge set | No |

The smoke run is a separate command. The main command does not start it, and does not stop because of it. The supplement
to C has its own runner, [`src/optimization_time.py`](../../src/optimization_time.py). These commands call paid APIs;
for what can be recomputed for free, see [reproducing.md](../reproducing.md).

**Resuming.** Running a command again continues a condition when its experiment ID, condition, manifest hash,
scenario snapshot and code revision are the same. If they differ, the old result is moved to an
`…-incompatible-<time>` directory and the condition starts again.

**One summary.** The runner writes `summary.json` and `summary.md` with macro and micro outcome match, judge pass rate,
`pass^3`, mean turns, a matched difference with a bootstrap interval for A and C, automated safety counts with an upper
bound for zero events, and the C2 tolerance curve. Compared with the design, it has no compatibility check, no
differences per scenario or slice, no win/tie/loss counts, and no counts of missing or unparsed verdicts. The interval
for B and the scenario tables were made separately. [`scripts/reanalyze_saved_results.py`](../../scripts/reanalyze_saved_results.py)
now recomputes the main numbers, the intervals by family and the corrected C2 curve; see
[recomputed tables](recomputed-tables.md). Costs in money are not estimated anywhere.

**Metadata.** The family, split and tags of a scenario are in `truth.experiment` of the snapshot, and the runtime cannot
read them. Reports store the experiment, condition, manifest hash, snapshot hash, code revision and model names.

**Tests.** The design asked for tests of the statistics and of the comparison. The runner of the supplement and the
reanalysis script have tests. The functions for the bootstrap, `pass^3` and the summary in `src/optimization.py` have
none. No unit test calls a real model.

## What not to do

- Do not run dozens of configurations on all 23 cases and publish the maximum as an unbiased result.
- Do not change bot, simulator, judge, rubric, prompt, and sample size together.
- Do not call repeated trajectories independent customer scenarios.
- Do not let `--reps-map` silently redefine the estimand through micro-weighting.
- Do not use judge-score standard deviation alone as uncertainty in a condition difference.
- Do not optimize the final challenge set or read its failure traces before freezing the winner.
- Do not combine a privacy leak and a tone score in one compensating weighted average.
- Do not interpret a non-significant result as equivalence; use an explicit non-inferiority margin.
- Do not claim a provider's temperature zero is deterministic without measuring it.
- Do not train a router on a few dozen scenarios and present it as deployable.

> **Takeaway.** Repetition is not generalization, a table diff is not an effect estimate, and the best average
> score is not necessarily a deployable choice.  Once the scenario bank, uncertainty, and selection
> rule are designed correctly, the same harness can support credible prompt and model optimization.

## Success criteria set in advance

The design named these criteria for a complete optimization phase. The right column was added after the runs.

| Criterion | Met |
|---|---|
| A versioned development/selection/challenge scenario design | Yes |
| At least one controlled prompt/model comparison with fixed simulator and judge | Yes |
| A predeclared primary endpoint and safety gates | Yes; the gate for unsupported commitments was not applied before selection |
| Macro effects and scenario-clustered uncertainty | Yes; by family only in the later reanalysis |
| Reliability (`pass^k`) and safety denominators | Yes; `pass^3` on safe outcome at first |
| Slice/interaction analysis | In part, in the result pages |
| Constrained safety/helpfulness selection | In part, for the same reason as the gate |
| One final held-out evaluation | No |
| A trace-backed lesson, including a negative or null result if that is what occurred | Yes |
| Optional: a budget-matched human-versus-reflective prompt optimization ablation | No |

A web dashboard, online traffic allocator, learned router, or production feature store was left out on purpose. None of
them would make the experimental claims stronger.

## Research references

### Agent reliability and evaluation

- Yao et al., [*τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World
  Domains*](https://arxiv.org/abs/2406.12045) (ICLR 2025).  Introduces `pass^k` for repeated agent
  reliability in simulated user–agent interactions.
- Hua et al., [*Flaw or Artifact? Rethinking Prompt Sensitivity in Evaluating
  LLMs*](https://aclanthology.org/2025.emnlp-main.1006/) (EMNLP 2025).  Shows that apparent prompt
  sensitivity can partly come from the evaluator, reinforcing the need to separate treatment from
  measurement artifacts.
- Sclar et al., [*Quantifying Language Models' Sensitivity to Spurious Features in Prompt
  Design*](https://proceedings.iclr.cc/paper_files/paper/2024/hash/6c0e99d736da621403018ca7b32b1a4d-Abstract-Conference.html)
  (ICLR 2024).  Motivates evaluation across plausible prompt formats rather than one template.

### Automatic prompt and compound-system optimization

- Zhou et al., [*Large Language Models Are Human-Level Prompt
  Engineers*](https://arxiv.org/abs/2211.01910) (APE, 2022).  Generate-and-select instruction search.
- Yang et al., [*Large Language Models as Optimizers*](https://arxiv.org/abs/2309.03409) (OPRO,
  2023).  Uses scored solution history in a meta-prompt to propose improvements.
- Guo et al., [*Connecting Large Language Models with Evolutionary Algorithms Yields Powerful Prompt
  Optimizers*](https://proceedings.iclr.cc/paper_files/paper/2024/hash/9156b0f6dfa9bbd18c79cc459ef5d61c-Abstract-Conference.html)
  (EvoPrompt, ICLR 2024).
- Opsahl-Ong et al., [*Optimizing Instructions and Demonstrations for Multi-Stage Language Model
  Programs*](https://aclanthology.org/2024.emnlp-main.525/) (MIPRO, EMNLP 2024).  Joint instruction
  and demonstration optimization with stochastic evaluation and a surrogate model.
- Chen et al., [*PRompt Optimization in Multi-Step Tasks*](https://aclanthology.org/2024.emnlp-main.226/)
  (PROMST, EMNLP 2024).  Human feedback rules and heuristic-guided search for agents.
- Yuksekgonul et al., [*TextGrad: Automatic “Differentiation” via
  Text*](https://arxiv.org/abs/2406.07496) (2024; published in *Nature*, 2025).  Propagates textual
  feedback through compound systems.
- Agrawal et al., [*GEPA: Reflective Prompt Evolution Can Outperform Reinforcement
  Learning*](https://arxiv.org/abs/2507.19457) (2025).  Reflects on trajectories and evolves a
  Pareto population with relatively few rollouts.
- Li et al., [*Robust Prompt Optimization for Large Language Models Against Distribution
  Shifts*](https://aclanthology.org/2023.emnlp-main.95/) (EMNLP 2023).  Demonstrates vulnerability of
  prompt optimization to subpopulation shift.
- Zhang et al., [*TextReg: Mitigating Prompt Distributional Overfitting via Regularized Text-Space
  Optimization*](https://arxiv.org/abs/2605.21318) (2026 preprint).  Directly studies narrow,
  overlong optimizer rules and out-of-distribution generalization.
- Zhao et al., [*Gradient-Guided Multi-Judge Prompt
  Optimization*](https://aclanthology.org/2026.acl-long.1089/) (ACL 2026).  Uses multiple judges to
  reduce evaluator-specific overfitting and improve transfer.

### Cost-aware model selection

- Chen, Zaharia, and Zou, [*FrugalGPT: How to Use Large Language Models While Reducing Cost and
  Improving Performance*](https://arxiv.org/abs/2305.05176) (2023).  Prompt adaptation,
  approximation, and learned LLM cascades.
- Ding et al., [*Hybrid LLM: Cost-Efficient and Quality-Aware Query
  Routing*](https://proceedings.iclr.cc/paper_files/paper/2024/hash/b47d93c99fa22ac0b377578af0a1f63a-Abstract-Conference.html)
  (ICLR 2024).
- Ong et al., [*RouteLLM: Learning to Route LLMs with Preference
  Data*](https://arxiv.org/abs/2406.18665) (ICLR 2025).  Learns a cost/quality router between strong
  and weak models.

### Statistical reporting

- Berg-Kirkpatrick, Burkett, and Klein, [*An Empirical Investigation of Statistical Significance in
  NLP*](https://aclanthology.org/D12-1091/) (EMNLP-CoNLL 2012), and Koehn,
  [*Statistical Significance Tests for Machine Translation Evaluation*](https://aclanthology.org/W04-3250/)
  (2004), for paired resampling traditions in NLP.
- Benjamini and Hochberg, [*Controlling the False Discovery Rate: A Practical and Powerful Approach
  to Multiple Testing*](https://academic.oup.com/jrsssb/article/57/1/289/7035855) (1995), for
  exploratory families of secondary comparisons.

These references support the methods; they do not imply that benchmark results transfer directly to
Meridian.  In particular, several automatic-optimization results are preprints or task-specific.
The design treats their methods as hypotheses to test, not guaranteed upgrades.
