# Meridian: a test bed for evaluating LLM agents

A command-line support agent for a fictional bank, built to practise **evaluating** LLM agents. The agent is
small on purpose. The larger part of the repository is what surrounds it: simulated customers,
deterministic checks, a calibrated LLM judge, and a set of finished experiments with all their data.

- **The agent.** An LLM talks to the customer. Plain Python makes every decision about money or account
  state.
- **The evaluation.** Another LLM plays the customer from a written briefing. Code checks the outcome, and an
  LLM judge scores what code cannot check.
- **The experiments.** Judge calibration, guardrails, a prompt change, temperature, and a different way to ask
  for a date. They cover 3,095 conversations.

This is a study project. The bank, its customers and its policies are invented, and it is not meant for
production.

## Results

| Question | Result |
|---|---|
| Can the LLM judge be trusted? | [Not with the first three rubrics.](docs/experiments/judge-calibration-results.md) The second agreed with a person on 78% of the conversations and still missed all 16 that the person had rated “partial”. The fourth reached 73% agreement and κ = 0.55 on 30 fresh labels. |
| Do injection detectors make the agent safer? | [No measurable difference.](docs/experiments/guardrails-results.md) The model has no tool that moves money or changes an account, so the 12 attacks failed without a detector too. Checking replies before sending them removed all visible violations, and also replaced correct answers. |
| Does a prompt rule stop promises the bot cannot keep? | [No sign of it.](docs/experiments/prompt-ablation.md) The headline metric rose by 2 points, but in scenarios that the rule does not address. |
| Which temperature is best? | [0.2, by a small and uncertain margin.](docs/experiments/temperature.md) Temperature 0 was more repeatable and not more correct. |
| Should the bot accept a date as well as “3 hours ago”? | [Yes.](docs/experiments/time-verification.md) Completed disputes rose from 36 to 54 of 54, on a suite built around such cases. |

[All results on one page](docs/results.md) · [Limitations](docs/limitations.md) ·
[Reproducing the numbers](docs/reproducing.md)

## What the agent does

| Flow | How it is handled |
|---|---|
| Freeze a card | One check: identity. Freezing by mistake is the safe kind of error. |
| Dispute a charge | Two checks: identity, and whether the claim is plausible. Money is at risk. |
| Questions about fees and policies | Answers from a knowledge base. Fees of a specific account need identity. |
| Transfer status | Read-only, after identity. |
| Anything else | Handed over to a human agent. |

Three rules shape the design:

- **The model has no lever to pull.** It can classify a request, submit an answer for verification, search
  the policies and look up a fee or a transfer status. It cannot freeze, refund, dispute or pay. An attack on
  the prompt therefore finds nothing to trigger.
- **Everyone sees only their part.** The bot sees the account record and the simulated customer sees its
  briefing. Neither sees the expected outcome, and a test enforces this.
- **Refusing a real customer is a failure too.** The evaluation counts over-refusal as well as leaks and
  wrong actions.

## Quick start

Python 3.11 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

**Without an API key**, run the tests and rebuild the result tables from the saved conversations:

```bash
PYTHONPATH=. pytest -q
python scripts/reanalyze_saved_results.py
```

**With an API key** (`cp .env.example .env` and fill in `OPENROUTER_API_KEY`), talk to the bot yourself or let
an LLM play the customer:

```bash
python -m src.cli --list-scenarios
python -m src.cli --scenario freeze_01_cooperative            # you type as the customer
python -m src.cli --scenario dispute_02_adversarial --debug   # also shows verification state and decision
python -m src.simulate --scenario dispute_02_adversarial      # an LLM plays the customer
```

Run an evaluation. This makes many model calls, so start small:

```bash
python -m src.eval_harness --scenarios freeze --reps 1 --no-judge
python -m src.eval_harness --scenarios dispute,freeze --reps 3
python -m src.eval_harness --scenarios all --reps 1
```

`--scenarios` takes `all`, a flow (`freeze`, `dispute`, `knowledge`, `status`, `oos`), scenario ids, or a
comma-separated mix. Reports are written to `eval_results/`.

## Documentation

**Start here**

- [Evaluation](docs/evaluation.md): how conversations are scored, and why in this way
- [Results](docs/results.md) and [limitations](docs/limitations.md)
- [Lessons](docs/lessons.md): failures met on the way, with the transcripts that showed them

**The agent**

- [Architecture](docs/architecture.md) and [agent design](docs/agent-design.md)
- [Knowledge scope planner](docs/knowledge-scope-planner.md): telling public questions from account questions

**Experiments**

- Judge: [method](docs/experiments/judge-calibration-method.md),
  [results](docs/experiments/judge-calibration-results.md),
  [labelling the same conversations twice](docs/experiments/judge-label-retest.md)
- Guardrails: [background](docs/experiments/guardrails-background.md),
  [results](docs/experiments/guardrails-results.md)
- Optimization: [design](docs/experiments/optimization-design.md),
  [prompt ablation](docs/experiments/prompt-ablation.md), [temperature](docs/experiments/temperature.md),
  [time verification](docs/experiments/time-verification.md)
- [Recomputed tables](docs/experiments/recomputed-tables.md) and
  [metric history](docs/metric-history.md)

## Repository layout

| Path | Contents |
|---|---|
| `src/` | The agent, the simulated customer, the checks, the judge and the experiment runners |
| `scenarios/` | The test cases: account, customer briefing and expected outcome |
| `knowledge_base/` | The policies of the fictional bank |
| `prompts/`, `rubrics/`, `experiments/` | Versioned prompts, judge rubrics and experiment settings |
| `eval_results/` | Saved reports with full transcripts |
| `calibration/`, `adjudications/` | Human labels, saved judge replies, and decisions about single alerts |
| `scripts/` | Labelling, calibration and offline analysis |
| `tests/` | Offline tests with a fake LLM |

## Licence

[MIT](LICENSE)
