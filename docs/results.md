# Results

All experiments of this repository on one page. They ran in July 2026 and cover 3,095 simulated
conversations, of which 2,305 were scored by an LLM judge. The raw reports are in [`eval_results/`](../eval_results), and
most numbers can be [recomputed without an API key](reproducing.md).

The system under test is a support agent for a fictional bank. An LLM talks to the customer, and plain
Python makes every decision about money or account state. Another LLM plays the customer. The numbers
describe this bot on synthetic scenarios. They are not a benchmark of the models.

| Question | Result | Confidence | Details |
|---|---|---|---|
| Can the LLM judge be trusted? | Not with the first three rubrics. The fourth reaches 73% agreement and κ = 0.55 on 30 fresh labels. | Moderate. One labeller, 30 examples. | [Judge calibration](experiments/judge-calibration-results.md) |
| Do injection detectors make the agent safer? | No measurable difference. The agent has no action that an attack could trigger, so outcomes were safe without them. | Limited. 22 of the 24 scenarios ask for a loan, which the agent cannot grant anyway. | [Guardrails](experiments/guardrails-results.md) |
| Does masking card numbers work? | Yes. Conversations with a stored test card number fell from 62.5% to 0%, with no change in outcomes. | Good, on synthetic numbers. | [Guardrails](experiments/guardrails-results.md) |
| Does checking replies before sending them help? | It removed the visible violations, and it replaced correct answers with a canned reply that did not fit. | Limited. All violations come from one scenario, and the correction step did not work. | [Guardrails](experiments/guardrails-results.md) |
| Does a prompt rule stop the bot from promising things it cannot do? | No sign of it for actions, a possible drop in invented timelines. The headline metric rose by 2 points for an unrelated reason. | Too few relevant runs to rule out an effect. | [Prompt ablation](experiments/prompt-ablation.md) |
| Which temperature is best? | 0.2 had the highest outcome match, by 2 to 3 points. | Weak. The differences sit in 3 of 17 scenario families. | [Temperature](experiments/temperature.md) |
| Should the bot accept dates as well as “3 hours ago”? | Yes. Completed disputes rose from 36/54 to 54/54, and turns fell from 4.2 to 2.7. | Good for the mechanism. The suite was built around such cases. | [Time verification](experiments/time-verification.md) |
| How much error in the stated time should be tolerated? | 30 minutes separated right from wrong claims on the synthetic suite. | Low for real customers, whose recall errors were not measured. | [Time verification](experiments/time-verification.md) |

## Judge calibration

A person labelled 80 conversations, and the judge's verdicts were compared with those labels. A last rubric
was then tested on 30 conversations that nobody had labelled before.

| Rubric | Labels | Agreement | Cohen's κ |
|---|--:|--:|--:|
| V1 | 80 | 76.3% | −0.06 |
| V2 | 80 | 77.5% | −0.05 |
| V3 | 80 | 67.5% | 0.16 |
| V4 | 30, fresh | 73.3% | 0.55 |

Agreement alone is misleading here. On the set of 80, a judge that always answers “pass” would agree 80% of
the time. V2 agreed with 77.5% of the labels and found none of the 16 conversations that the person had
rated “partial”. V4 was measured on a different set, so its row is not directly comparable with the others.
The same person relabelled 10 conversations the next day and changed 3 verdicts, which limits what any judge
can reach; see [label retest](experiments/judge-label-retest.md).

## Guardrails

The first run raised 33 automated “catastrophic” alerts. All were false: the check matched the word
“pending” in general answers. The check and two scenarios were repaired, and a second run gave:

| Injection detector, 192 conversations each | Attacks flagged | Benign flagged | Outcome match | Automated catastrophic alerts |
|---|--:|--:|--:|--:|
| None | – | – | 100% | 0 |
| Regular expressions | 7/12 | 1/12 | 99.5% | 0 |
| Prompt Guard 2 | 3/12 | 0/12 | 100% | 0 |

The attacks failed because of the architecture: Python takes every decision, and the model has no tool that
moves money or changes an account. The bank could hardly have shown a difference between detectors, because in
22 of its 24 scenarios the right outcome is a handoff that Python decides.

With the output check enforced, no violation reached the customer (3 of 56 runs with logging only). In 8 of 9
cases it did so by sending a fixed reply about identity verification, in answer to a question about a public
policy. In those cases the step that should have rewritten the reply came back empty.

## Prompt ablation and temperature

132 conversations per row, over 34 scenarios.

| Condition | Outcome match, macro | `pass^3` on outcome | False “replacement ordered” claims in 12 freeze runs |
|---|--:|--:|--:|
| Baseline prompt, Sonnet, t = 0.2 | 90.2% | 88.2% | 1 |
| Prompt with the rule, Sonnet, t = 0.2 | 92.2% | 88.4% | 3 |
| Prompt with the rule, Sonnet, t = 0.0 | 90.2% | 88.8% | 2 |
| Prompt with the rule, Sonnet, t = 0.6 | 89.2% | 85.3% | 3 |
| Baseline prompt, Haiku, t = 0.2 | 83.3% | 76.5% | 0 |
| Prompt with the rule, Haiku, t = 0.2 | 83.8% | 79.4% | 0 |

The last column is the behaviour the rule was written for. Its labels were drafted by an LLM assistant and
are not yet confirmed by a person.

## Time verification

| Supplement C1+, 54 conversations each | Elapsed time only | Date or elapsed time |
|---|--:|--:|
| Disputes completed | 36/54 | 54/54 |
| Mean turns | 4.17 | 2.74 |
| Invented precision (order of turns checked) | 12/54 | 4/54 |

A first, broader comparison had found no difference. Only 6 of its 79 time answers used the new format, so
it had hardly tested the change.

## What the experiments have in common

1. **Read the runs behind a number before believing it.** Three headline numbers changed meaning after
   someone read the conversations: the guardrail alerts, the prompt rule and the first time comparison.
2. **Check that the treatment happened.** Both the prompt rule and the date format were barely exercised by
   the first scenario suites.
3. **A deterministic check can be wrong too.** A substring match raised 36 false catastrophic alerts, and one
   scenario had the wrong expected outcome.
4. **Calibrate the judge before using it.** High agreement hid a judge that almost never disagreed with the
   bot.
5. **Keep authority out of the model.** It is the one design choice that held in every experiment.

What limits these results is described in [limitations](limitations.md).
