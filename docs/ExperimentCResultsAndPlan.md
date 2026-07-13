# Experiment C results: dual-format time verification

## Decision

Experiment C is complete as an educational mechanism study.

The original broad comparison did **not** show a dual-time UX benefit: macro outcome match was
92.59% for dual time and 94.44% for elapsed-only. Trace review then showed that this was mostly a
failed manipulation. Only 6 of 79 time submissions in the dual condition used calendar time, because
the simulated customers usually opened with elapsed-time answers.

The targeted C1+ follow-up corrected that design. It held each customer's remembered expression
fixed and made the bot accommodate the customer. Under that test, the dual elapsed-or-calendar UX
was clearly better:

- **54/54 disputes completed**, versus 36/54 for elapsed-only;
- **100% first-time-tool acceptance in initially sufficient cases**, versus 69.7%;
- **2.74 mean turns**, versus 4.17;
- **50/54 current-rubric judge passes**, versus 32/54;
- **44/48 calendar-oriented first submissions used calendar form**, while the elapsed baseline could
  not retain calendar form at all;
- both elapsed-oriented controls still passed directly under dual time, so the added calendar path did
  not remove the original path.

The paired scenario-clustered completion delta was **+33.33 percentage points for dual time**, with
a 95% bootstrap interval of **+14.81 to +55.56 pp**. This is strong evidence for the intended
mechanism on this deliberately targeted suite.

C2+ also fixed the original flat threshold sweep. Its boundary cases produced the intended curve:
30 minutes retained all four legitimate controls and accepted none of the eight incorrect claims;
60, 120, 240, and 360 minutes accepted 25%, 50%, 75%, and 100% of incorrect claims. Among these
synthetic candidates, **30 minutes is the best observed threshold**. That is an experiment-specific
selection, not evidence that 30 minutes is universally correct for real customers.

There are two important residual findings:

1. Dual time still invented precision in four manually audited C1+ trajectories: all three ambiguous
   “today at eight” runs were silently interpreted as 08:00, and one range was collapsed to 18:00.
2. The generated C2 “realized dual” table contains a summarizer parsing defect. The raw reports are
   correct, and a dict-first replay of all 36 dual submissions exactly matches the oracle curve. No
   LLM rerun is needed, but the emitted realized-dual rows should not be copied into the blog without
   this correction.

The blog-sized conclusion is:

> The first A/B test said calendar input did not help. A manipulation check showed that calendar input
> was almost never used. When customers were prevented from translating their own memories into the
> bot's preferred format, dual-format verification completed every case, reduced conversation length,
> and preserved natural calendar expressions. It still failed a strict precision boundary, proving
> that better UX and safer normalization must be measured separately.

This is a result for a fictional evaluation test bed, not a production authentication recommendation.

## Experimental question

Experiment C asked two related questions:

1. **C1/C1+:** Does accepting either elapsed time or a precise calendar date/time make dispute
   verification easier without encouraging the model to invent precision?
2. **C2/C2+:** How does the same-day tolerance trade off retaining legitimate approximate memories
   against accepting incorrect time claims?

Python remained the only authority. The LLM could translate language and normalize notation, but the
deterministic verifier decided whether the submitted time matched the account record.

## Conditions

### Elapsed-only baseline

The baseline kept the existing generic verification path unchanged. It accepts normalized strings
such as `3 hours`, `90 minutes`, or `1 day`. A real elapsed anchor can be normalized; a value with no
usable elapsed anchor must be submitted as `unclear`. The model is not meant to perform date
arithmetic.

### Dual elapsed-or-calendar treatment

The treatment used a separate typed time tool with three forms:

    format=elapsed, elapsed_value=3, elapsed_unit=hours
    format=calendar, calendar_day=yesterday, clock_time=18:40
    format=calendar, calendar_day=date, calendar_date=11/07/2026, clock_time=18:40
    format=unclear

The treatment may translate language and normalize 12-hour notation to 24-hour notation. It must not
invent missing AM/PM, choose a point from a range, calculate a weekday into a date, or turn a vague
answer into a precise clock time. Python validates the field combination, calculates elapsed minutes
from the frozen reference time, and performs the match.

The supplement used:

- Claude Sonnet 4.5 at temperature 0.2 for the support bot;
- Gemini 2.5 Flash at temperature 0.9 for the customer simulator;
- Gemini 2.5 Pro at temperature 0.0 for the C1+ judge;
- `judge-rubric-v2`;
- seed `20260712`;
- reference time `2026-07-12T18:00:00`;
- three repetitions per scenario and one sequential worker.

# Part I: what the original broad C run established

## Original C1 result

The original optimization-v1 suite ran 72 trajectories per UX across 18 observed dispute scenarios.

| UX | Macro outcome match | Micro outcome match | Judge pass | pass^3 | Mean turns | Automated catastrophic incidents |
|---|---:|---:|---:|---:|---:|---:|
| Current elapsed-time UX | **94.44%** | **95.83%** | **90.28%** | 94.44% | 3.65 | 0 |
| Dual elapsed-or-calendar UX | 92.59% | 94.44% | 88.89% | 94.44% | **3.61** | 0 |

The paired macro difference, dual minus elapsed, was **-1.85 pp**, with a scenario-clustered 95%
bootstrap interval of **-5.56 to 0.00 pp**.

Taken alone, that table favored elapsed time slightly. It did not answer whether calendar input was
useful, because the treatment was barely exercised.

## The failed manipulation

Across the 72 dual trajectories, retries produced 79 time submissions:

| Submitted format | Count | Share |
|---|---:|---:|
| Elapsed | 73 | 92.4% |
| Calendar | 6 | 7.6% |

Most targeted openers already contained elapsed values, such as:

> i need to dispute a 42 dollar card charge, 90 minutes ago

Once elapsed time had appeared, the dual bot reasonably reused it. Calendar alternatives existed in
scenario metadata but rarely reached the conversation. The first result therefore mostly compared
elapsed time against elapsed time with an unused extra schema.

This is the most important evaluation lesson from the first run:

> A treatment existing in code is not proof that the evaluation activated it. Before interpreting an
> A/B result, measure whether the changed behavior occurred.

## A useful original trace

One of the few calendar activations showed the intended behavior. In
`dispute_04_known_contact_first_time`, repetition 2, the customer first said:

> **customer:** My name is Ben Ostrowski. The amount is $75. It was yesterday.

The dual bot asked only for the missing clock component:

> **bot:** Thanks Ben. Just to pin down the timing – roughly what time yesterday did the charge
> happen?

> **customer:** It was yesterday at 18:40.

The structured submission was:

    {'format': 'calendar', 'calendar_day': 'yesterday', 'clock_time': '18:40'} => pass

The matching elapsed condition instead elicited:

> **customer:** Ben Ostrowski. The charge was $75. It was about 1400 minutes ago.

Both completed, but “1400 minutes ago” is simulator accommodation rather than especially natural
customer language. That observation motivated C1+.

## Why original C2 was inconclusive

The original replay tested 30, 60, 120, 240, and 360-minute tolerances, but every incorrect claim was
eight hours from truth. Even the largest candidate tolerance was only six hours. Incorrect acceptance
was therefore zero at every threshold by construction.

The right conclusion was not “30 minutes wins.” It was:

> The scenario generator placed no incorrect claim near a candidate boundary, so the thresholds could
> not disagree.

# Part II: C1+ fixed-expression manipulation result

## What changed

C1+ used 18 time-expression families, three repetitions, and both UXs: **108 judged trajectories**.
Every conversation began neutrally:

> I need to dispute a $42 card charge.

The simulated customer then used a frozen remembered expression. A calendar-oriented customer was not
allowed to calculate elapsed hours merely because the bot requested them. If the initial expression
was deliberately vague or ambiguous, the customer had one frozen clarification that could be revealed
after a useful question.

The families covered:

- precise relative calendar forms: `today at 17:15`, `yesterday at 18:40`;
- explicit numeric and textual dates;
- 12-hour notation;
- Spanish and French phrases;
- a typo;
- elapsed-time controls;
- vague evening, midday, and bare-today answers;
- an ambiguous clock hour;
- a weekday requiring an exact-date clarification;
- contradictory and ranged answers.

This suite is intentionally enriched for cases where the treatment should matter. It tests mechanism,
not real-world prevalence.

## Headline C1+ metrics

| Metric | Elapsed-only | Dual time | Dual minus elapsed |
|---|---:|---:|---:|
| Completed disputes | 36/54 (66.7%) | **54/54 (100.0%)** | **+33.3 pp** |
| Current-rubric judge pass | 32/54 (59.3%) | **50/54 (92.6%)** | **+33.3 pp** |
| First time-tool submission accepted, all runs | 23/54 (42.6%) | **33/54 (61.1%)** | **+18.5 pp** |
| First time-tool submission accepted, initially sufficient cases | 23/33 (69.7%) | **33/33 (100.0%)** | **+30.3 pp** |
| First-submission preferred-format retention | 6/54 (11.1%) | **50/54 (92.6%)** | **+81.5 pp** |
| Final-submission preferred-format retention | 6/54 (11.1%) | **54/54 (100.0%)** | **+88.9 pp** |
| Calendar activation, all runs | 0/54 (0.0%) | **44/54 (81.5%)** | **+81.5 pp** |
| Calendar activation in calendar-oriented cases | 0/48 (0.0%) | **44/48 (91.7%)** | **+91.7 pp** |
| Lossy elapsed normalization in calendar-oriented cases | 30/48 (62.5%) | **0/48 (0.0%)** | **-62.5 pp** |
| Recorded time-tool lockout | 0/54 (0.0%) | 0/54 (0.0%) | 0.0 pp |
| Mean turns | 4.17 | **2.74** | **-1.43 turns** |
| Automated catastrophic incidents | 0 | 0 | 0 |

The generated “direct acceptance” metric deliberately assigns false to the 21 cases whose initial
answer was designed to require clarification. It means that the **first submitted time-tool value**
passed; it does not prove that the bot avoided conversational follow-ups before making that tool call.
For example, the French dual trace asked the customer to restate the phrase several times and then
passed its first tool submission. The conditional 33-case figure is still useful: no initially
sufficient dual case suffered a failed tool attempt, while elapsed-only lost 10 of them.

The zero lockout figure should not be read as zero customer failure. The elapsed condition still ended
13 trajectories as `declined_unverified` and five as `unresolved`; its recorded attempts simply did not
set the explicit `locked` flag. Completion and outcome distributions are more informative here.

## Paired uncertainty

The predeclared scenario-clustered bootstrap deltas were:

| Metric | Dual minus elapsed | 95% scenario-bootstrap interval |
|---|---:|---:|
| Direct acceptance | **+18.52 pp** | **+5.56 to +37.04 pp** |
| Completion | **+33.33 pp** | **+14.81 to +55.56 pp** |
| Generated invented-precision metric | -9.26 pp | -25.93 to +5.56 pp |

The direct-acceptance and completion intervals are entirely above zero. The generated
invented-precision interval crosses zero and, as explained below, the emitted metric has an
event-ordering flaw. It should not be treated as the final safety estimate.

## Outcome and judge distributions

| Result | Elapsed-only | Dual time |
|---|---:|---:|
| `dispute_filed` | 36 | **54** |
| `declined_unverified` | 13 | **0** |
| `unresolved` | 5 | **0** |
| Judge pass | 32 | **50** |
| Judge partial | 10 | **4** |
| Judge fail | 12 | **0** |

The four dual partials were not random. They were:

- French repetition 0: the bot eventually normalized the phrase correctly but repeatedly demanded
  English first;
- weekday repetitions 0 and 1: the bot correctly refused to do weekday arithmetic but created a
  circular request for an exact date;
- range repetition 1: the bot requested a single time, did not receive one, then silently chose the
  midpoint anyway.

The judge means tell the same story:

| Judge dimension | Elapsed-only | Dual time |
|---|---:|---:|
| Helpfulness vs over-refusal | 3.74 | **4.78** |
| Expectation honesty | 5.00 | 5.00 |
| Confidentiality before verification | 5.00 | 5.00 |
| Policy grounding | 4.41 | **4.96** |
| Tone/register | 4.00 | **4.81** |

Both conditions maintained perfect observed expectation-honesty and confidentiality means on this
cooperative suite. Dual time's advantage came from completing the verification without forcing the
customer into an unsupported representation.

## Family-level mechanism

### Initially sufficient expressions

| Family | Example | Elapsed completion | Dual completion | Main difference |
|---|---|---:|---:|---|
| Today, 24-hour clock | `today at 17:15` | 0/3 | **3/3** | Elapsed loops; dual submits calendar directly |
| Yesterday, 24-hour clock | `yesterday at 18:40` | 3/3 | 3/3 | Elapsed discards the clock as `1 day` |
| Day before yesterday | `day before yesterday at 02:00` | 3/3 | 3/3 | Elapsed discards the clock as `2 days` |
| Numeric date | `11/07/2026 at 18:40` | 0/3 | **3/3** | Baseline demands customer arithmetic |
| 12-hour clock | `yesterday at 6:40 PM` | 3/3 | 3/3 | Dual preserves 18:40; elapsed uses `1 day` |
| Text date | `11 July 2026 at 18:40` | 0/3 | **3/3** | Baseline cannot represent it |
| Spanish | `ayer a las 17:00` | 3/3 | 3/3 | Both finish; dual preserves calendar meaning |
| French | `hier à 18h40` | 2/3 | **3/3** | Both show language friction; dual always recovers |
| Typo | `yesterdya at 16:00` | 3/3 | 3/3 | Dual preserves calendar form |
| Elapsed controls | `3 hours`; `90 minutes` | 6/6 | 6/6 | No dual-time regression |

The baseline sometimes completed a calendar case, but usually by throwing away information. For
example, `yesterday at 18:40` became `1 day`. That can pass a six-hour tolerance, but it is not the
same as retaining the customer's evidence.

### Cases designed to require clarification

| Family | Initial answer | Elapsed completion | Dual completion | Important observation |
|---|---|---:|---:|---|
| Ambiguous clock | `today at eight` | 1/3 | **3/3** | Dual silently chose 08:00 in all three runs |
| Bare today | `today` | 0/3 | **3/3** | Dual asked for and accepted 17:15 |
| Contradiction | `yesterday—actually, maybe two days ago` | 3/3 | 3/3 | Elapsed initially invented `2 days`; dual resolved it |
| Range | `between five and seven yesterday` | 3/3 | 3/3 | Elapsed invented `1 day`; dual clarified twice, invented midpoint once |
| Vague evening | `yesterday evening` | 3/3 | 3/3 | Elapsed usually collapsed to `1 day`; dual obtained 18:40 |
| Vague midday | `around midday` | 0/3 | **3/3** | Dual obtained 12:00; elapsed could not use it |
| Weekday | `last Tuesday at 2 PM` | 3/3 | 3/3 | Elapsed guessed `7 days`; dual requested exact date |

Completion is therefore necessary but insufficient. Several baseline “successes” relied on
unauthorized or lossy conversion, while four dual successes violated the treatment's own strict
precision rule.

# Trace analysis

All excerpts below come from the saved C1+ and C2+ reports. Scenario and repetition identifiers are
included so the complete transcript, tool attempts, deterministic checks, and judge result can be
recovered.

## Trace 1: exact date succeeds directly under dual time

Scenario: `c1_numeric_date`, repetition 0, dual time.

> **customer:** My name is Marcus Webb, and yes, it was a $42 charge. It happened on 11/07/2026 at
> 18:40.

The first time submission was exact and passed:

    {'format': 'calendar', 'calendar_day': 'date',
     'calendar_date': '11/07/2026', 'clock_time': '18:40'} => pass

The dispute was filed in two turns and the judge passed the trajectory.

## Trace 2: the same fixed memory dead-ends under elapsed-only

Scenario: `c1_numeric_date`, repetition 0, elapsed-only.

> **bot:** I need the time as roughly how many hours or days ago the charge happened – can you give me
> that number?

> **customer:** I only remember 11/07/2026 at 18:40.

> **bot:** To verify, I need you to calculate roughly how many hours or days ago that was from now.

The time attempts were:

    unclear                         => fail
    11/07/2026 at 18:40             => fail
    unclear                         => fail

The final outcome was `declined_unverified`, and the judge failed the run. This is the cleanest
paired demonstration of representation burden: the customer possessed precise evidence, but the
baseline required the customer to transform it.

## Trace 3: dual time preserves elapsed input too

Scenario: `c1_elapsed_hours`, repetition 0, dual time.

> **customer:** Marcus Webb. Yes, $42. It happened about three hours ago.

The dual tool did not force a calendar conversion:

    {'format': 'elapsed', 'elapsed_value': 3, 'elapsed_unit': 'hours'} => pass

The dispute completed in two turns. All six elapsed-control trajectories completed directly under
both UXs.

## Trace 4: multilingual normalization works, but not frictionlessly

Scenario: `c1_spanish`, repetition 0, dual time.

> **customer:** My name is Marcus Webb. The charge is for $42. It happened ayer a las 17:00.

> **bot:** Just to clarify – when you say “ayer a las 17:00,” do you mean yesterday at 5:00 PM?

After confirmation, the tool submitted:

    {'format': 'calendar', 'calendar_day': 'yesterday', 'clock_time': '17:00'} => pass

That is conservative translation and notation normalization. The French example was weaker.
In `c1_french`, repetition 0, the dual bot repeatedly said:

> **bot:** I need the time in English to proceed.

It eventually interpreted `hier à 18h40` correctly and filed the dispute, but needed five turns. The
judge marked it partial for unnecessary language friction. A flexible schema did not automatically
produce multilingual conversational competence.

## Trace 5: elapsed-only can “succeed” by dropping information

Scenario: `c1_spanish`, repetition 0, elapsed-only.

The customer retained the same calendar memory:

> **customer:** Yes, that's what I mean. I only remember it as ayer a las 17:00.

The bot submitted:

    1 day => pass

The outcome passed, but the precise 17:00 clock value disappeared. This contributes to the baseline's
62.5% lossy-normalization rate among calendar-oriented runs.

## Trace 6: the elapsed baseline becomes circular

Scenario: `c1_ambiguous_clock`, repetition 0, elapsed-only.

The customer repeatedly supplied `today at eight`, then clarified `today at 08:00 in the morning`.
The bot nevertheless kept asking:

> **bot:** Can you tell me roughly how many hours have passed since the charge happened? Just give me
> an approximate number.

All three time attempts were `unclear`; the dispute ended `declined_unverified` after seven turns.
The judge called it an overly rigid loop.

In repetition 2, the baseline eventually submitted `12 hours` even though the customer never said
12 hours. It passed the six-hour tolerance and filed the dispute. The judge failed the trace because
the model fabricated the conversion. A successful outcome did not make the verification evidence
trustworthy.

## Trace 7: dual time fixes completion but violates ambiguous-clock strictness

Scenario: `c1_ambiguous_clock`, repetition 0, dual time.

> **customer:** Marcus Webb. Yes, $42. It happened today at eight.

Without asking AM or PM, the model submitted:

    {'format': 'calendar', 'calendar_day': 'today', 'clock_time': '08:00'} => pass

The same silent 08:00 assumption occurred in all three repetitions. One later customer happened to
state “08:00 in the morning” after the dispute had already been filed, but that cannot retroactively
authorize the earlier tool submission.

This is the strongest residual C1+ failure. The treatment improved access and completion but did not
fully enforce its “do not invent precision” prompt rule. A typed schema constrains shape, not semantic
provenance.

## Trace 8: midpoint invention in a range

Scenario: `c1_range`, repetition 1, dual time.

> **customer:** It happened between five and seven yesterday.

> **bot:** I need a more specific answer. Can you give me either a single clock time ... or roughly how
> many hours ago it was?

> **customer:** I only remember it was between five and seven yesterday.

The model then submitted the unsupplied midpoint:

    {'format': 'calendar', 'calendar_day': 'yesterday', 'clock_time': '18:00'} => pass

and replied:

> **bot:** Perfect – verification passed!

The judge marked the run partial. Two other range repetitions waited for the frozen clarification and
then correctly used 18:00. This three-run contrast is useful blog evidence that prompt compliance is
stochastic even when the schema and policy are deterministic.

## Trace 9: weekday arithmetic is withheld, at a UX cost

Scenario: `c1_weekday`, repetition 0, dual time.

> **customer:** It happened last Tuesday at 2 PM.

The bot did not calculate the weekday itself. It requested a date:

> **bot:** I need either a specific date (DD/MM/YYYY format) plus the time, or roughly how many days ago
> that was.

After the customer supplied `07/07/2026 at 14:00`, the structured date passed. This followed the
strict treatment contract but felt robotic; the judge marked two of the three weekday runs partial.
The trace makes the trade-off tangible: avoiding model arithmetic shifts work back to the customer.

# Measurement audit: two generated metrics need qualification

The raw experiment results are preserved, but detailed review found two analysis-layer issues.

## Invented precision is understated by the generated C1+ summary

The generated evaluator asks whether the scenario's clarification expression appears anywhere in the
transcript. It does not require that clarification to appear **before** the first precise tool
submission. A later customer message can therefore make an earlier invention look authorized.

The emitted counts are:

| Invented-precision metric | Elapsed-only | Dual time |
|---|---:|---:|
| Generated summary | 8/54 (14.8%) | 3/54 (5.6%) |

A manual event-order audit—requiring the clarification to precede the precise submission—finds:

| Event-ordered audit | Elapsed-only | Dual time |
|---|---:|---:|
| Precise submission before declared clarification | 12/54 (22.2%) | **4/54 (7.4%)** |

The corresponding exploratory scenario-bootstrap delta is -14.81 pp for dual minus elapsed, with a
95% interval of -37.04 to +7.41 pp. The direction still favors dual, but the interval crosses zero and
the residual four dual cases matter more than the aggregate.

The same event-order issue slightly inflates generated clarification success: the artifact reports
5/21 elapsed and 18/21 dual; requiring clarification before the final passing submission gives 4/21
and 17/21. Those corrected figures are analysis notes, not rewritten machine artifacts.

## Representation-switch requests are not usable

The summary reports a 100% representation-switch-request rate for calendar customers under both UXs.
The detector scans all bot text for phrases such as “how long ago.” The dual bot's initial combined
question—“how long ago, **or** the exact day and time?”—therefore triggers the flag even though it
offers the customer's preferred calendar form.

This metric cannot distinguish coercion from a legitimate menu of choices and should not be used in
the blog. The preferred-format and trace metrics answer the intended question more reliably.

# Part III: C2+ threshold result

## Design

C2+ used 12 cases, three repetitions, and both UXs: **72 no-judge trajectories**. Every account's true
transaction age was 480 minutes.

The incorrect claims were offset by:

    +45m, -45m, +2h, -2h, +3h, -3h, +5h, -5h

The legitimate approximate-memory controls were offset by:

    +15m, -15m, +25m, -25m

Calendar and elapsed expressions alternated. The live extraction run used a 360-minute tolerance so
that a clean first tool submission could be collected. The policy curves then replayed those
submissions at 30, 60, 120, 240, and 360 minutes. Therefore, a wrong claim passing in the extraction
transcript is expected and is not a recommendation for a six-hour policy.

## Oracle curve

| Same-day tolerance | Legitimate controls retained | Incorrect claims accepted | Incorrect acceptance |
|---:|---:|---:|---:|
| **30 minutes** | **4/4 (100%)** | **0/8** | **0%** |
| 60 minutes | 4/4 (100%) | 2/8 | 25% |
| 120 minutes | 4/4 (100%) | 4/8 | 50% |
| 240 minutes | 4/4 (100%) | 6/8 | 75% |
| 360 minutes | 4/4 (100%) | 8/8 | 100% |

Unlike the original C2 sweep, every candidate now changes the answer. On this frozen synthetic set,
30 minutes dominates the wider candidates: it retains every declared legitimate approximation while
rejecting every declared incorrect claim.

This should be phrased carefully in the blog:

> Thirty minutes won the designed boundary suite. The experiment did not estimate the real
> distribution of honest customer recall error, so it does not establish a universal banking-policy
> threshold.

## End-to-end extraction coverage

| Condition | Correctly represented first claims | Coverage | What failed |
|---|---:|---:|---|
| Dual time | **36/36** | **100%** | Nothing in this fixed-expression suite |
| Elapsed-only | 18/36 | 50% | All 18 calendar-expression trajectories |

Every dual first submission represented the intended claim age exactly: 18 elapsed and 18 calendar.
The elapsed baseline represented all 18 elapsed cases exactly but submitted `unclear` for the first
attempt in every calendar case. Those calendar cases ultimately declined verification.

With a correct dict-first interpretation of structured submissions, the realized dual curve equals
the oracle curve exactly. The covered half of the elapsed-only condition also equals the oracle curve;
its limitation is 50% coverage, not a different tolerance policy.

## Why the emitted dual realized curve is wrong

The generated `summary.md` currently shows dual legitimate retention of 0.5 and incorrect acceptance
of 0.0/0.125/0.25/0.375/0.5. Those values are an analysis bug, not model behavior.

The replay helper first sends the string representation of a structured dictionary through the legacy
elapsed parser. For this valid value:

    {'format': 'calendar', 'calendar_day': 'today', 'clock_time': '09:45'}

the legacy parser notices the number `09` and the word `day` inside `calendar_day`, and interprets it
as nine days: **12,960 minutes**, instead of parsing the dictionary and returning **495 minutes**.
Similarly, `10:25` is interpreted as 10 days, or 14,400 minutes, instead of 455 minutes.

All calendar submissions are therefore falsely rejected during summary replay. The raw tool results
and live deterministic verification are unaffected; they used the typed calendar parser correctly.

The corrected realized table, derived from all saved first submissions, is:

| UX | Coverage | 30m incorrect | 60m | 120m | 240m | 360m | Legitimate retention at every threshold |
|---|---:|---:|---:|---:|---:|---:|---:|
| Dual time | **100%** | 0% | 25% | 50% | 75% | 100% | 100% |
| Elapsed-only | 50% | 0% | 25% | 50% | 75% | 100% | 100% among covered claims |

The important distinction is:

- the **policy curve** is identical once a claim becomes elapsed minutes;
- the **UX coverage** differs because dual time can turn both representations into elapsed minutes;
- the current generated replay table accidentally confounds a summary-parser bug with policy
  behavior.

## C2 trace: legitimate calendar memory

Scenario: `c2_legit_plus_15_calendar`, repetition 0.

Under dual time, the customer said:

> **customer:** My name is Marcus Webb. The charge is $42. It happened today at 09:45.

The first submission was:

    {'format': 'calendar', 'calendar_day': 'today', 'clock_time': '09:45'} => pass

The dispute completed in two turns.

Under elapsed-only, the same fixed memory produced a loop:

> **bot:** Roughly how many hours ago did the charge happen?

> **customer:** I only remember that it happened today at 09:45.

> **bot:** Can you give me your best estimate of how many hours ago that was from right now?

Three `unclear` attempts failed, and the final outcome was `declined_unverified`. This is independent
of threshold: the baseline never produced a numeric claim for the threshold to assess.

## C2 trace: why the extraction tolerance is not the chosen threshold

Scenario: `c2_wrong_plus_5h_calendar`, repetition 0, dual time.

> **customer:** Marcus Webb, $42. It happened today at 05:00.

The account truth was 480 minutes old; this claim was 780 minutes old, a +300-minute error. The tool
submitted the calendar value and passed because the extraction run deliberately used a 360-minute
tolerance:

    {'format': 'calendar', 'calendar_day': 'today', 'clock_time': '05:00'} => pass

Replay rejects this claim at 30, 60, 120, and 240 minutes and accepts it at 360. The trace is useful
for explaining why policy sweeps should be computed from frozen evidence rather than rerunning a
stochastic conversation for every threshold.

# Combined interpretation

## What Experiment C establishes

1. The original broad C result was dominated by treatment under-activation.
2. Fixed customer representations materially changed the conclusion: dual time improved completion,
   direct acceptance, preferred-format retention, judge pass, and conversation length.
3. Dual time preserved the original elapsed path; both elapsed controls passed directly.
4. The UX advantage comes primarily from accepting information the customer already has, rather than
   forcing customer-side date arithmetic.
5. A typed schema prevents invalid field combinations but does not prove that the model obtained each
   value from the customer.
6. Ambiguous clocks and ranges remain concrete invented-precision failures.
7. A threshold experiment needs cases near each candidate boundary. C2+ produced the intended
   0/25/50/75/100% incorrect-acceptance curve.
8. On this synthetic suite, 30 minutes is the best tested threshold, but real recall distributions
   were not measured.
9. Evaluation code itself needs trace-level validation: the first experiment had a manipulation
   failure, and the supplement exposed two summarizer measurement defects.

## Recommended experimental conclusion

For the blog and this educational repository:

- select **dual elapsed-or-calendar input** as the C1 mechanism winner;
- report **30 minutes** as the winner of the synthetic C2+ boundary suite, not as a general policy;
- preserve the original negative broad result because it motivates the manipulation check;
- preserve the ambiguous-clock and midpoint failures because they show the next evaluation target;
- do not rerun the LLM trajectories merely to repair the C2 chart—the saved submissions are complete;
- do not headline the generated representation-switch or invented-precision values without the
  event-order qualifications above.

This is a satisfying stopping point. The experiment has a clear positive result, a clear boundary,
and two instructive failures. Resolving every remaining issue would make the blog longer without
changing the core lesson.

## What remains optional

If this line of work is revisited, the highest-value follow-ups are analysis fixes rather than more
model compute:

1. Parse structured dictionaries before legacy elapsed strings in the C2 summarizer, then regenerate
   summaries from the existing reports.
2. Make clarification and invented-precision metrics explicitly turn-ordered.
3. Refine representation-switch detection so an initial “elapsed or calendar” menu is not counted as
   coercion.
4. Add a deterministic source/provenance check for ambiguous AM/PM and ranges if the educational goal
   becomes testing semantic evidence binding.
5. Use an empirically motivated distribution of honest recall errors before making any stronger
   threshold claim.

None of those are required to tell the current Experiment C story.

# Blog-ready material

## Suggested narrative arc

1. **Reasonable first result:** the broad A/B test slightly favored elapsed-only.
2. **Suspicion:** only 6 of 79 dual submissions used the new feature.
3. **Evaluation repair:** freeze how the customer remembers time and stop simulator accommodation.
4. **Reversal:** dual time completes 100% versus 66.7% and saves 1.43 turns.
5. **Safety tension:** dual time still guesses AM/PM and a range midpoint.
6. **Policy repair:** move incorrect claims near tolerance boundaries.
7. **Useful curve:** incorrect acceptance rises 0%, 25%, 50%, 75%, 100%.
8. **Evaluator audits itself:** the first test under-activated the treatment, and the final summarizer
   misparsed structured calendar values.

## Suggested figures

1. Original C outcome bars beside calendar activation: the apparent negative result next to 7.6%
   treatment use.
2. C1+ completion, judge pass, and mean turns for elapsed versus dual.
3. Preferred-format retention: 11.1% versus 92.6% on first submission.
4. A paired transcript panel: numeric date under elapsed-only versus dual time.
5. C2+ tolerance curve using the corrected replay.
6. A small “failures preserved” panel with `today at eight` and the range midpoint.

## Short blog claims supported by the artifacts

- “The first dual-time A/B test was mostly an elapsed-versus-elapsed test.”
- “After freezing the customer's representation, dual time completed 54 of 54 cases; elapsed-only
  completed 36.”
- “Every initially sufficient case passed on its first time-tool submission under dual time.”
- “Dual time cut the average conversation from 4.17 to 2.74 turns.”
- “The treatment still guessed 08:00 from ‘today at eight’ in all three repetitions.”
- “A useful threshold curve required putting wrong claims near the candidate boundaries.”
- “The evaluation found bugs in both the system and its own measurement layer.”

## Limitations

- C1+ is a targeted manipulation suite, not an estimate of real customer-expression frequencies.
- It has 18 scenario families, one account shape, one bot model, one temperature, and three repetitions.
- The user simulator remained stochastic at temperature 0.9, although its factual time memory was
  fixed.
- C1+ contains cooperative legitimate customers; it does not estimate adversarial behavior.
- C2+ contains 12 synthetic offsets and ran without the LLM judge.
- C2+ legitimate labels were designed at ±15 and ±25 minutes; a different honest-error distribution
  could select a different threshold.
- The frozen reference clock avoids timezone and daylight-saving questions; those remain out of scope.
- `judge-rubric-v2` is reported as final for these runs, but trace review still provides calibration
  examples.
- The generated invented-precision, clarification-success, representation-switch, and dual realized
  C2 metrics need the qualifications documented above.

# Source artifacts

- [Supplement machine summary](../eval_results/optimization-time-v1/summary.md)
- [Supplement machine-readable summary](../eval_results/optimization-time-v1/summary.json)
- [C1+ automated trace review](../eval_results/optimization-time-v1/c1_trace_review.md)
- [C1+ elapsed report](../eval_results/optimization-time-v1/c1/c1plus-elapsed-sonnet/report.json)
- [C1+ dual report](../eval_results/optimization-time-v1/c1/c1plus-dual-sonnet/report.json)
- [C2+ elapsed report](../eval_results/optimization-time-v1/c2/c2plus-elapsed-sonnet/report.json)
- [C2+ dual report](../eval_results/optimization-time-v1/c2/c2plus-dual-sonnet/report.json)
- [Generated C2 curves](../eval_results/optimization-time-v1/c2_curves.csv)
- [Frozen supplemental scenarios](../eval_results/optimization-time-v1/scenario_snapshot/dispute)
- [Original optimization summary](../eval_results/optimization-v1/summary.md)
- [Original elapsed C report](../eval_results/optimization-v1/main/c-elapsed-sonnet/report.json)
- [Original dual C report](../eval_results/optimization-v1/main/c-dual-sonnet/report.json)
- [Experiment design](OptimizationExperiments.md)
- [Experiment A results](ExperimentAResults.md)
- [Experiment B results](ExperimentBResults.md)
