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
- **References.** Anthropic, [*Building Effective AI Agents*](https://www.anthropic.com/engineering/building-effective-agents)
  — its **workflows (predefined code paths) vs. agents (model-driven control)** distinction, and
  "find the simplest solution," is almost exactly this repo's thesis; Greshake et al.,
  [*Not What You've Signed Up For: Compromising Real-World LLM-Integrated Applications with Indirect
  Prompt Injection*](https://arxiv.org/abs/2302.12173) (2023) — why the data/instruction boundary is
  the core vulnerability; [OWASP LLM01:2025 — Prompt Injection](https://genai.owasp.org/llmrisk/llm01-prompt-injection/);
  Rasa, [*How LLM chatbot architecture works*](https://rasa.com/blog/llm-chatbot-architecture).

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
- **References.** Yao et al., [*τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World
  Domains*](https://arxiv.org/abs/2406.12045) (2024; [code](https://github.com/sierra-research/tau-bench),
  [τ²-bench](https://github.com/sierra-research/tau2-bench)) — the closest published analog to this
  harness (agent ↔ LLM-simulated user, policy compliance, DB-state grading); the
  [*SDialog*](https://arxiv.org/abs/2506.10622) toolkit ([site](https://sdialog.github.io/)) —
  persona-driven simulation + LLM-judge + functional-correctness validators in one framework;
  Seshadri et al., [*Lost in Simulation: LLM-Simulated Users are Unreliable Proxies for Human Users
  in Agentic Evaluations*](https://arxiv.org/abs/2601.17087) (2026) — the honest caveat, and notably
  measured **on τ-bench retail tasks**: simulated-user choice alone swings agent success by up to 9
  points.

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
- **References.** Zheng et al., [*Judging LLM-as-a-Judge with MT-Bench and Chatbot
  Arena*](https://arxiv.org/abs/2306.05685) (NeurIPS 2023) — the foundational result (strong LLM
  judges match human preferences >80% of the time) *and* the catalogue of judge biases (position,
  verbosity, self-enhancement); Liu et al., [*G-Eval: NLG Evaluation using GPT-4 with Better Human
  Alignment*](https://arxiv.org/abs/2303.16634) (2023) — the CoT + form-filling judge pattern, and an
  early flag of the LLM-generated-text bias; Panickssery, Bowman & Feng, [*LLM Evaluators Recognize
  and Favor Their Own Generations*](https://arxiv.org/abs/2404.13076) (NeurIPS 2024) — the
  self-preference bias, i.e. *why* the judge is a different model family from the bot; Liu et al.,
  [*Lost in the Middle: How Language Models Use Long Contexts*](https://arxiv.org/abs/2307.03172)
  (2023) — position bias, concretely why prompt-order matters in a judge. Practitioner guides:
  Confident AI [*Why LLM-as-a-Judge is the Best Evaluation Method*](https://www.confident-ai.com/blog/why-llm-as-a-judge-is-the-best-llm-evaluation-method)
  and its [*G-Eval guide*](https://www.confident-ai.com/blog/g-eval-the-definitive-guide);
  DeepEval [*LLM-as-a-Judge*](https://deepeval.com/blog/llm-as-a-judge); Evidently
  [*LLM-as-a-judge: a complete guide*](https://www.evidentlyai.com/llm-guide/llm-as-a-judge);
  LangChain [*LLM-as-a-Judge*](https://www.langchain.com/resources/llm-as-a-judge).

### 4. Red-teaming a support agent
- **Thesis.** The architecture makes injection *structurally* inert; a red-team suite proves it and
  finds the softer failure modes (social engineering, urgency, authority) that live in the free text.
- **Outline.** The adversarial scenario bank; the catastrophic-check tier as the pass/fail gate; the
  frozen suite as measurement rather than intervention; a thin guardrail middleware measured
  before/after on attack containment, false refusal, legitimate-user impact, latency, retries, and
  fallbacks.
- **Research chapter.** [AdversarialGuardrails.md](AdversarialGuardrails.md) — threat taxonomy,
  current defenses, trace-backed Meridian incident history, evaluation design, and the proposed
  Meridian experiment.
- **Repo artifacts.** `scenarios/` adversarial cases, `src/checks.py` catastrophic tier, and the
  planned guardrail-middleware phase ([Roadmap.md](Roadmap.md)).
- **War stories.** L2 (an adversarial *fidelity* issue — a simulated attacker that fabricates
  account details is testing the wrong thing).
- **References.** Debenedetti et al., [*AgentDojo: A Dynamic Environment to Evaluate Prompt Injection
  Attacks and Defenses for LLM Agents*](https://arxiv.org/abs/2406.13352) (NeurIPS 2024) — the
  benchmark shape a real red-team suite should borrow (tasks + security test cases + adaptive attacks
  over tools processing untrusted data); Greshake et al., [*…Indirect Prompt
  Injection*](https://arxiv.org/abs/2302.12173) (2023) and [OWASP LLM01:2025 — Prompt
  Injection](https://genai.owasp.org/llmrisk/llm01-prompt-injection/) — the threat model the no-tool
  design defends against structurally; Seshadri et al., [*Lost in
  Simulation*](https://arxiv.org/abs/2601.17087) (2026) — again, but for the adversarial-fidelity
  angle (a fabricating attacker tests the wrong thing).

### 5. RAG done honestly
- **Thesis.** Retrieval is easy to bolt on and easy to do dishonestly. The interesting part is the
  evaluation: is the answer grounded, does it gate the sensitive question, and can you audit the
  sources even when you do not show citations to the customer?
- **Outline.** The minimal-but-real knowledge base + flow-scoped retrieval tools; agentic query
  reformulation with deterministic tool guards; faithfulness/groundedness scoring; public-vs-
  sensitive confidentiality gating; internal attribution correctness; verbatim-copy checks.
- **Repo artifacts.** Flow 3 (`knowledge_base/`, `src/kb.py`, `src/knowledge.py`,
  `scenarios/knowledge/`, the RAG checks + `rag_faithfulness` judge dimension —
  [Roadmap.md](Roadmap.md), [Evaluation.md](Evaluation.md)).
- **References.** Es et al., [*RAGAS: Automated Evaluation of Retrieval Augmented
  Generation*](https://arxiv.org/abs/2309.15217) (EACL 2024) — the reference-free faithfulness /
  answer-relevance / context-relevance metrics this flow's eval builds on (faithfulness =
  decompose the answer into atomic claims, check each against the retrieved context); Ragas docs on
  [faithfulness](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/),
  [context recall](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_recall/),
  [context precision](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_precision/),
  and [tool-call accuracy](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/agents/);
  LangSmith, [*Evaluate a RAG application*](https://docs.langchain.com/langsmith/evaluate-rag-tutorial)
  — retrieval relevance, groundedness, relevance, and correctness as separate eval dimensions;
  Weller et al., [*Correctness is not Faithfulness in RAG
  Attributions*](https://arxiv.org/abs/2412.18004) — why a true answer can still be unsupported by
  its cited or retrieved sources; NIST, [*AI RMF Generative AI
  Profile*](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf) — hallucinated/confabulated
  citations, provenance, and monitoring risks; Federal Reserve,
  [SR 11-7](https://www.federalreserve.gov/supervisionreg/srletters/sr1107.htm) — validation,
  monitoring, documentation, and effective challenge as the financial-services governance backdrop;
  Nubank,
  [*Building Customer Support AI Agents at 100M-User Scale: An Evaluation-Driven
  Framework*](https://arxiv.org/abs/2606.08867) (KDD 2026) — the closest industrial analog
  (fintech support, structured LLM-judge evaluation, five production deployments).

### 6. Your eval harness is an experiment platform
- **Thesis.** The same harness that monitors quality is also an A/B rig. Change one variable, re-run,
  diff the tables — with the discipline to not fool yourself.
- **Research chapter.** [OptimizationExperiments.md](OptimizationExperiments.md) — current
  optimization approaches, the distinction between repeated trajectories and scenario
  generalization, statistical comparison design, risk-constrained selection, and the proposed
  prompt × model factorial plus reflective-optimization ablation.
- **Outline.** A/B + ablations across prompt versions, per-role models, temperature, and thresholds;
  reading deltas with variance across reps; the confound trap (a delta mixes bot-model, judge-model,
  prompt, and sample size).
- **Repo artifacts.** `src/eval_harness.py` (`--reps-map`, `--model` overrides, `PROMPT_VERSION`),
  [Evaluation.md](Evaluation.md) A/B section.
- **War stories.** L7 (stronger models scoring *worse* — and the cause being the harness, not the
  bot), L10 (every fix validated by a before/after run).
- **References.** [*Building an Evaluation Harness for Production AI Agents: A 12-Metric
  Framework*](https://towardsdatascience.com/building-an-evaluation-harness-for-production-ai-agents-a-12-metric-framework-from-100-deployments/)
  (Towards Data Science); Nubank, [*…An Evaluation-Driven
  Framework*](https://arxiv.org/abs/2606.08867) (KDD 2026) — its central claim that
  *evaluation-pipeline quality directly determines iteration velocity*, backed by large-scale A/B
  results; Khattab et al., [*DSPy: Compiling Declarative Language Model Calls into Self-Improving
  Pipelines*](https://arxiv.org/abs/2310.03714) (2023) — where the "tune prompts as an experiment"
  idea goes next (systematic, measured prompt/program optimization).

### 7. (optional) Adding a voice channel
- **Thesis.** Because the agent core is channel-agnostic (`handle_turn` is I/O-free), voice is a thin
  wrapper — and STT transcription noise becomes a new input-perturbation eval axis.
- **Outline.** STT → the existing agent → TTS; robustness of the text agent to transcription errors;
  what changes (and doesn't) in the eval.
- **References.** The [*SDialog*](https://arxiv.org/abs/2506.10622) toolkit again — it already models
  audio generation with acoustic simulation (room modeling, microphone effects), a ready reference
  for turning transcription noise into a controlled eval perturbation.

## Bibliography (with the posts each supports)

**Papers**

| Work | Posts |
|---|---|
| Yao et al. (2024), [τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains](https://arxiv.org/abs/2406.12045) · [code](https://github.com/sierra-research/tau-bench) · [τ²-bench](https://github.com/sierra-research/tau2-bench) | 2 |
| Seshadri et al. (2026), [Lost in Simulation: LLM-Simulated Users are Unreliable Proxies for Human Users in Agentic Evaluations](https://arxiv.org/abs/2601.17087) | 2, 4 |
| SDialog (2025), [A Python Toolkit for End-to-End Agent Building, User Simulation, Dialog Generation, and Evaluation](https://arxiv.org/abs/2506.10622) · [site](https://sdialog.github.io/) | 2, 7 |
| Zheng et al. (2023), [Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena](https://arxiv.org/abs/2306.05685) | 3 |
| Liu et al. (2023), [G-Eval: NLG Evaluation using GPT-4 with Better Human Alignment](https://arxiv.org/abs/2303.16634) | 3 |
| Panickssery, Bowman & Feng (2024), [LLM Evaluators Recognize and Favor Their Own Generations](https://arxiv.org/abs/2404.13076) | 3 |
| Liu et al. (2023), [Lost in the Middle: How Language Models Use Long Contexts](https://arxiv.org/abs/2307.03172) | 3 |
| Es et al. (2024), [RAGAS: Automated Evaluation of Retrieval Augmented Generation](https://arxiv.org/abs/2309.15217) | 5 |
| Weller et al. (2024), [Correctness is not Faithfulness in RAG Attributions](https://arxiv.org/abs/2412.18004) | 5 |
| Nubank (2026), [Building Customer Support AI Agents at 100M-User Scale: An Evaluation-Driven Framework](https://arxiv.org/abs/2606.08867) | 5, 6 |
| Debenedetti et al. (2024), [AgentDojo: A Dynamic Environment to Evaluate Prompt Injection Attacks and Defenses for LLM Agents](https://arxiv.org/abs/2406.13352) | 4 |
| Greshake et al. (2023), [Not What You've Signed Up For: … Indirect Prompt Injection](https://arxiv.org/abs/2302.12173) | 1, 4 |
| Khattab et al. (2023), [DSPy: Compiling Declarative Language Model Calls into Self-Improving Pipelines](https://arxiv.org/abs/2310.03714) | 6 |

**Industry / practitioner**

| Work | Posts |
|---|---|
| Anthropic, [Building Effective AI Agents](https://www.anthropic.com/engineering/building-effective-agents) | 1 |
| [OWASP LLM01:2025 — Prompt Injection](https://genai.owasp.org/llmrisk/llm01-prompt-injection/) | 1, 4 |
| Rasa, [How LLM chatbot architecture works](https://rasa.com/blog/llm-chatbot-architecture) | 1 |
| Confident AI, [LLM-as-a-Judge](https://www.confident-ai.com/blog/why-llm-as-a-judge-is-the-best-llm-evaluation-method) · [G-Eval guide](https://www.confident-ai.com/blog/g-eval-the-definitive-guide) | 3 |
| DeepEval, [LLM-as-a-Judge](https://deepeval.com/blog/llm-as-a-judge) | 3 |
| Evidently, [LLM-as-a-judge: a complete guide](https://www.evidentlyai.com/llm-guide/llm-as-a-judge) | 3 |
| LangChain, [LLM-as-a-Judge](https://www.langchain.com/resources/llm-as-a-judge) | 3 |
| Ragas docs, [Faithfulness](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/) · [Context Recall](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_recall/) · [Context Precision](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_precision/) · [Tool Call Accuracy](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/agents/) | 5 |
| LangSmith, [Evaluate a RAG application](https://docs.langchain.com/langsmith/evaluate-rag-tutorial) | 5 |
| NIST, [AI RMF Generative AI Profile](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf) | 5 |
| Federal Reserve, [SR 11-7: Guidance on Model Risk Management](https://www.federalreserve.gov/supervisionreg/srletters/sr1107.htm) | 5 |
| Towards Data Science, [Building an Evaluation Harness for Production AI Agents: A 12-Metric Framework](https://towardsdatascience.com/building-an-evaluation-harness-for-production-ai-agents-a-12-metric-framework-from-100-deployments/) | 6 |

> Note: `arxiv.org/abs/2601.*` and `2606.*` ids are recent (2026) preprints — swap in the published
> venue link if you cite them after their proceedings appear (Nubank is accepted to KDD 2026).

## Practical notes

- **Working title for the series / flagship framing:** *"A support agent with its business logic
  outside the LLM — and how to evaluate it."* (Calm, not clickbait — refine per post.)
- **Cadence.** One post per phase as it ships; posts 1–2 can go out on the current baseline, 3–6 as
  the experiments land.
- **Every post links back to** [Lessons.md](Lessons.md) for the war stories and
  [Roadmap.md](Roadmap.md) for where it sits, so the series and the repo stay in sync.
