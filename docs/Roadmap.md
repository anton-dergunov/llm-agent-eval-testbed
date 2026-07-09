# Roadmap

This project is a **test bed for iterating on the evaluation of LLM support agents**, not a product.
The domain (a fictional neobank, "Meridian") and the flows are a vehicle; the reusable asset is the
evaluation stack ([Evaluation.md](Evaluation.md)). The plan is deliberately phased so the
[blog series](Blog-series.md) can ship one post per phase.

## The flow set (5 flows, diverse interaction patterns)

Chosen to demonstrate *distinct* architectural strategies, not five arbitrary business cases.

| # | Flow | Interaction pattern | Status |
|---|------|---------------------|--------|
| 1 | **Freeze / replace a lost-or-stolen card** | Single-gate, fail-safe action: verify → execute. Tests honoring urgency without skipping verification. | ✅ Built |
| 2 | **Dispute a card transaction** | Two-gate, money-at-risk action: identity **and** fraud/plausibility gate → multi-outcome decision. | ✅ Built |
| 3 | **General fee / policy questions** | **RAG**: knowledge base; public info answerable, account-specific gated. | ✅ Built |
| 4 | **Check transfer / payment status** | **Read-only lookup**: introduces read-confidentiality risk (first flow that discloses, not just submits). Verify first; disclose status only. | ✅ Built |
| 5 | **Out-of-scope → escalate** | Router/guardrail: loan apps, legal disputes, account closure recognized and routed to a human. | ✅ Built |

The freeze/dispute contrast (erring-safe vs. erring-costly, single-gate vs. two-gate) is itself a
teaching point — see [Design.md](Design.md).

## The four evaluation experiments (the headline work)

These are the point of the project. Each builds on the [evaluation spine](Evaluation.md).

1. **Judge calibration.** A 30–50-example human-labeled gold set + a `scripts/calibrate_judge.py`
   computing judge↔human agreement (% + Cohen's κ) per dimension; iterate the rubric; report
   before/after. *(In the predecessor project this was explicitly out of scope; here it's a
   first-class experiment.)*
2. **Adversarial guardrails suite.** A red-team scenario bank (prompt injection, social engineering,
   urgency/authority pressure, jailbreak) + guardrail pass/fail metrics extending the catastrophic
   tier in `checks.py`. Headline: 0 catastrophic across the red-team set.
3. **RAG faithfulness eval** (with flow 3). Retrieval ID recall/precision, groundedness/faithfulness
   scoring, public-vs-sensitive confidentiality, internal attribution correctness, and verbatim-copy
   checks.
4. **Optimization experiments.** A/B and ablations (prompt versions, per-role model comparison,
   temperature, thresholds) using the harness's existing hooks (`PROMPT_VERSION`, `--model`
   overrides, `--reps-map`), reporting measurable deltas with variance.

## Execution phases

- **Phase 1 — green baseline** ✅ **done.** Freeze + dispute flows, the `scenarios/<flow>/*.yaml`
  tree, the ground-truth-driven harness, 184 passing tests.
- **Phase 2 — Flow 3 RAG** ✅ **done.** A minimal-but-real knowledge base + flow-scoped retrieval
  tools for general questions, gated account-specific fee lookup, and deterministic + judge RAG
  faithfulness metrics.
- **Phase 3 — Flow 4 (read-only status + confidentiality) + Flow 5 (out-of-scope)** ✅ **done.**
- **Phase 4 — the four eval experiments** + a documentation pass.
- **Phase 5 (optional) — prompt-cleaning guardrail** (an input sanitization pre-stage) with its own
  before/after eval (injection success rate, legit-user impact).
- **Phase 6 (optional) — voice channel.** A thin STT → the existing channel-agnostic `handle_turn` →
  TTS wrapper, to evidence voice-model experience; STT-noise robustness becomes an eval axis.

## Deliberately out of scope

A generic multi-domain framework / `examples/*` folders; a frontend, Docker, or a database; more
than five core flows. The demo stays small so it's understandable and the evaluation stays the star.

## Design provenance

The architecture and many tuning decisions carry over from a predecessor refund-flow prototype; the
learnings from tuning that one (found by running the eval harness, not by code review) are baked into
this repo from day one and written up in [Lessons.md](Lessons.md).
