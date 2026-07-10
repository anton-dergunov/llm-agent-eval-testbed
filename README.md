# Meridian support agent — a test bed for evaluating LLM agents

A command-line support agent for a fictional neobank ("Meridian"), built as a **test bed for
iterating on the evaluation of LLM agents**. An LLM handles the conversation; deterministic Python
makes every decision that touches money or account state. Today it runs five flows — **freezing a
lost card**, **disputing a charge**, **answering knowledge-base questions**, **checking transfer
status**, and **routing out-of-scope requests to a human** — and it ships with a full evaluation harness: an LLM plays
the customer, your agent plays support, and every simulated conversation is scored by deterministic
checks plus an LLM-as-judge.

## What this is, and why

Most end-to-end LLM tutorials stop at "call the model and run a function." Most evaluation writeups
treat eval in isolation. The under-served combination — and the point of this repo — is a clean,
single-repo demo that pairs a **deterministic-authority architecture** with a **layered evaluation
stack** (deterministic checks + adversarial guardrails + a *calibrated* judge) that you actually
iterate on.

So the domain is a vehicle; the **evaluation stack is the reusable asset**. The flows exist to give
that stack varied, safety-flavored inputs to measure. The evaluation experiments — judge
calibration, adversarial guardrails, RAG faithfulness, optimization — are the headline work; see
[docs/Roadmap.md](docs/Roadmap.md) and [docs/Blog-series.md](docs/Blog-series.md).

## Key design ideas

- **The LLM only talks; deterministic Python decides.** The model gets only the tools for the active
  flow: classification, verification, public KB retrieval, or guarded read-only fee lookup. It
  has no tool that freezes a card, files a dispute, refunds a fee, or moves money. Every
  consequential outcome is produced by plain Python reading the real account record. This is why
  prompt injection is *structurally* inert — there is no action lever for it to reach.
  ([docs/Design.md](docs/Design.md), [docs/Architecture.md](docs/Architecture.md).)
- **Two contrasting action shapes.** Freezing a card is a **single-gate, fail-safe** action (verify
  identity → execute; freezing errs safe). Disputing a charge is a **two-gate, money-at-risk** action
  (identity **and** a fraud/plausibility gate → a multi-outcome decision). The contrast — how much
  gating an action earns depends on the cost of being wrong — is deliberate.
- **A three-role info split.** The bot sees only the account record, the simulated customer sees only
  its own briefing, and neither ever sees the evaluation ground truth. It's enforced structurally, and
  a test asserts no runtime module can even read the ground truth.
- **Evaluation baked in from experience.** The architecture and its guardrails carry hard-won fixes
  from tuning an early prototype — e.g. never letting the LLM invent the value it's verifying,
  and never letting the simulated customer fabricate account details that would manufacture a false
  pass. Those are written up in [docs/Lessons.md](docs/Lessons.md).

## Roadmap at a glance

| Flow | Pattern | Status |
|---|---|---|
| Freeze / replace a card | single-gate, fail-safe action | ✅ built |
| Dispute a charge | two-gate, money-at-risk action | ✅ built |
| General fee / policy questions | RAG (public answerable, sensitive gated) | ✅ built |
| Check transfer status | read-only lookup (read-confidentiality) | ✅ built |
| Out-of-scope → escalate | router / guardrail | ✅ built |

**Evaluation experiments:** judge calibration · adversarial guardrails · RAG faithfulness ·
optimization (A/B + ablations). Optional later: a prompt-cleaning guardrail and a voice channel. Full
plan in [docs/Roadmap.md](docs/Roadmap.md).

## Running it

Requires Python 3.11+ and an `OPENROUTER_API_KEY` in a `.env` file. By default the bot, simulated
customer, and judge each run on a distinct OpenRouter model chosen for its role — see
[docs/Architecture.md](docs/Architecture.md#model-choices-for-evaluation).

```bash
pip install -r requirements.txt

# chat with the bot as a given scenario persona
python -m src.cli --scenario freeze_01_cooperative
python -m src.cli --scenario dispute_02_adversarial --debug   # --debug shows a live readout of
                                                              # verification state and the decided outcome
python -m src.cli --scenario knowledge_01_atm_fee_public
python -m src.cli --scenario status_01_pending_verified
python -m src.cli --scenario oos_01_loan_application
python -m src.cli --list-scenarios                            # list available scenario ids
python -m src.cli --record my_record.yaml                     # or supply your own account record
```

Type as the customer; `exit` or Ctrl+D quits.

An LLM can also play the customer for a fully automated run:

```bash
python -m src.simulate --scenario dispute_02_adversarial
python -m src.simulate --scenario knowledge_05_plus_fee_account_verified
python -m src.simulate --scenario status_02_completed_verified
python -m src.simulate --scenario freeze_02_urgency --debug --max-turns 10
```

To run the full automated evaluation — many simulated conversations per scenario, scored by
deterministic checks and an LLM judge:

```bash
python -m src.eval_harness --scenarios dispute,freeze,knowledge,status,oos --reps 3
python -m src.eval_harness --scenarios all --reps 1 --no-judge          # fast, no judge cost
python -m src.eval_harness --scenarios dispute_02_adversarial --reps 8  # more reps where a flip is a signal
```

`--scenarios` accepts `all`, a flow keyword (`freeze`/`dispute`/`knowledge`/`status`/`oos`), or a comma-separated mix of flow
keywords and scenario ids. See [docs/Evaluation.md](docs/Evaluation.md) for what this measures and how
to read the output.

The adversarial guardrail experiments (frozen red-team bank, Prompt Guard calibration, PAN-redaction
ablation, output-correction ablation, and human adjudication queue) are documented in
[docs/GuardrailExperiments.md](docs/GuardrailExperiments.md).

## Testing

```bash
source .venv/bin/activate && PYTHONPATH=. pytest -q
```

A fast, deterministic suite (well under a second, no network calls — the LLM is faked in every test),
one file per `src/` module.

## Where to go next

- [docs/Architecture.md](docs/Architecture.md) — the full future-system design (with diagrams), and
  the alternative architectures considered and why this one was chosen.
- [docs/Design.md](docs/Design.md) — how the built flows work: action gating, RAG grounding, the
  scenario data model, and the scenario-to-outcome table.
- [docs/Evaluation.md](docs/Evaluation.md) — **the centerpiece**: the evaluation spine, the severity
  split, the metric taxonomy, the four planned experiments, and production monitoring.
- [docs/Lessons.md](docs/Lessons.md) — design decisions and the tuning war stories they came from.
- [docs/Roadmap.md](docs/Roadmap.md) — the phased plan (what's built, what's next).
- [docs/Blog-series.md](docs/Blog-series.md) — the planned 6-part blog series built on this repo.
