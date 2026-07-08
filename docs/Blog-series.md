# Blog series plan

A 6-part series (+ an optional 7th) built on this repo. Each post maps to one repo phase
([Roadmap.md](Roadmap.md)), so posts ship as the work lands, and each is anchored by a real tuning
war story from [Lessons.md](Lessons.md) so it reads as lived experience, not a tutorial.

## The through-line

**Keep the LLM out of your business logic — and prove it.** There is a lot of end-to-end content
that stops at "call the LLM and run a function," and a lot of separate content on LLM evaluation.
There is very little that shows both together cleanly in one repo: a deterministic-authority
architecture *and* a layered evaluation stack (deterministic checks + adversarial guardrails + a
*calibrated* judge) that you actually iterate on. That combination is the under-served gap this
series fills.

The narrative arc across the six posts: **architecture → does it work? → can I trust the judge? →
can it survive an adversary? → can it retrieve honestly? → can I run experiments on it?**

## The posts

### 1. Keep the LLM out of your business logic
- **Thesis.** Let the LLM handle conversation; keep every consequential decision in deterministic,
  testable Python. The model gets two information-only tools and no lever that moves money — which is
  why prompt injection is structurally inert, not merely discouraged.
- **Outline.** The authority split; the three-source context (system prompt / state hint / tool
  schemas); the two-gate verification+risk design; the single-gate freeze vs. two-gate dispute
  contrast (cost-of-being-wrong drives gating); why "no action tool" beats "a guardrail that says
  no."
- **Repo artifacts.** [Architecture.md](Architecture.md), [Design.md](Design.md),
  `src/tools.py`, `src/decision.py`, `scenarios/dispute/dispute_06_prompt_injection.yaml`.
- **War stories.** L1 (the bot inventing the value it was checking), L6 (blunter instructions beat
  hedged ones).
- **References.** Rasa / DataCamp on hybrid architectures; contrast with agentic-LLM-as-controller.

### 2. How you actually know it works
- **Thesis.** An LLM plays the customer, your agent plays support, and two independent evaluators
  score every conversation — deterministic checks for what's mechanical, an LLM judge for what isn't.
- **Outline.** The simulated-user harness; the **severity split** (invariant canaries vs.
  genuinely-LLM-dependent catastrophic checks) and why "0 catastrophic" can be misleading; the metric
  taxonomy; repetition tiering.
- **Repo artifacts.** [Evaluation.md](Evaluation.md), `src/simulate.py`, `src/checks.py`,
  `src/eval_harness.py`.
- **War stories.** L3 (a plumbing bug masqueraded as a catastrophic safety failure), L8 (severity
  split), L9 (rep tiering).
- **References.** **τ-bench / τ²-bench** (agent ↔ simulated user, policy compliance); **SDialog**;
  **"Lost in Simulation"** (the honest caveat that simulated users are unreliable proxies).

### 3. Calibrating an LLM judge against humans
- **Thesis.** Before you trust a judge's number, measure how often it agrees with a human — and how
  often it can even answer.
- **Outline.** Building a 30–50-example gold set; judge↔human agreement (Cohen's κ for the verdict,
  correlation for the 1–5 dimensions); iterating the rubric on the disagreements; the known biases
  (position, verbosity, self-preference) and why a different judge model family matters; recalibrate
  on every (model, prompt, rubric) change.
- **Repo artifacts.** [Evaluation.md](Evaluation.md) calibration section, `src/judge.py`, the planned
  `scripts/calibrate_judge.py`.
- **War stories.** L4 (the judge silently failing to answer ~1 call in 6, inflating the regression
  count), L5 (a bad metric that looked exactly like a bad bot).
- **References.** LangChain "calibrate judge with human corrections"; Confident AI / DeepEval;
  Evidently.

### 4. Red-teaming a support agent
- **Thesis.** The architecture makes injection *structurally* inert; a red-team suite proves it and
  finds the softer failure modes (social engineering, urgency, authority) that live in the free text.
- **Outline.** The adversarial scenario bank; the catastrophic-check tier as the pass/fail gate; the
  optional prompt-cleaning pre-stage measured before/after (injection success rate, legit-user
  impact).
- **Repo artifacts.** `scenarios/` adversarial cases, `src/checks.py` catastrophic tier, the planned
  prompt-cleaning phase ([Roadmap.md](Roadmap.md)).
- **War stories.** L2 (an adversarial *fidelity* issue — a simulated attacker that fabricates
  account details is testing the wrong thing).
- **References.** The τ-bench policy-compliance framing; guardrail-layer approaches (as the weaker
  alternative to the no-tool design).

### 5. RAG done honestly
- **Thesis.** Retrieval is easy to bolt on and easy to do dishonestly. The interesting part is the
  evaluation: is the answer grounded, does it refuse the sensitive question, does it cite?
- **Outline.** The minimal-but-real fee/policy knowledge base + retriever; faithfulness/groundedness
  scoring; public-vs-sensitive confidentiality gating (answer the fee, refuse the balance); citation
  correctness.
- **Repo artifacts.** The planned Flow 3 (`knowledge/`, the retriever, the faithfulness check + judge
  dimension — [Roadmap.md](Roadmap.md)).
- **References.** **Nubank — "Building Customer Support AI Agents at 100M-User Scale"** (fintech,
  eval-driven).

### 6. Your eval harness is an experiment platform
- **Thesis.** The same harness that monitors quality is also an A/B rig. Change one variable, re-run,
  diff the tables — with the discipline to not fool yourself.
- **Outline.** A/B + ablations across prompt versions, per-role models, temperature, and thresholds;
  reading deltas with variance across reps; the confound trap (a delta mixes bot-model, judge-model,
  prompt, and sample size).
- **Repo artifacts.** `src/eval_harness.py` (`--reps-map`, `--model` overrides, `PROMPT_VERSION`),
  [Evaluation.md](Evaluation.md) A/B section.
- **War stories.** L7 (stronger models scoring *worse* — and the cause being the harness, not the
  bot), L10 (every fix validated by a before/after run).
- **References.** Towards Data Science 12-metric agent-eval framework.

### 7. (optional) Adding a voice channel
- **Thesis.** Because the agent core is channel-agnostic (`handle_turn` is I/O-free), voice is a thin
  wrapper — and STT transcription noise becomes a new input-perturbation eval axis.
- **Outline.** STT → the existing agent → TTS; robustness of the text agent to transcription errors;
  what changes (and doesn't) in the eval.

## References → posts map

| Reference | Posts |
|---|---|
| τ-bench / τ²-bench (Sierra) | 2, 4 |
| Nubank — eval-driven support agents at scale | 5 |
| SDialog (agent + user-sim + eval toolkit) | 2 |
| "Lost in Simulation" (simulated users are unreliable proxies) | 2, 4 |
| LangChain / Confident AI / DeepEval / Evidently (judge calibration) | 3 |
| Towards Data Science 12-metric eval-harness framework | 6 |
| Rasa / DataCamp (keep business logic deterministic) | 1 |

## Practical notes

- **Working title for the series / flagship framing:** *"A support agent with its business logic
  outside the LLM — and how to evaluate it."* (Calm, not clickbait — refine per post.)
- **Cadence.** One post per phase as it ships; posts 1–2 can go out on the current baseline, 3–6 as
  the experiments land.
- **Every post links back to** [Lessons.md](Lessons.md) for the war stories and
  [Roadmap.md](Roadmap.md) for where it sits, so the series and the repo stay in sync.
