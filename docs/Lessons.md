# Lessons: design decisions and tuning learnings

This is the engineering-judgment layer of the project — the *why* behind the architecture and the
*what broke and how we knew* from actually running the evaluation loop. Most of these were found the
hard way, by an eval-harness run turning red and being traced to a mechanism, on the predecessor of
this repo (a refund-flow slice for a different domain). **They are baked into this repo from day
one** — each lesson links to the code and test that now embodies it — so this doc is both a portfolio
artifact and the source material for the [blog series](Blog-series.md).

Each entry: the symptom, the root cause, the fix (or decision), and the transferable principle.

---

## L1 — Don't let the LLM supply the fact it's checking

**Symptom.** An unverified caller was granted a money action. The verification gate had three
factors (name, amount, time); the caller guessed name and amount, and for "when did this happen?"
said only a vague "today" — yet the time factor *passed*.

**Root cause.** The bot was instructed to normalize a loose time phrase into a canonical `"<number>
<unit>"` string before the deterministic checker saw it. Faced with a bare "today," the model
*invented* "0 hours" — and then the deterministic check dutifully compared the bot's own guess
against the real 90-minute age, well within tolerance, and passed. The customer never supplied the
value that verified them; the model did, on their behalf.

**Fix.** The model may normalize a time answer **only when the customer's own words carry a real
anchor** (an explicit count, an unambiguous near-zero idiom, or a relative-day word). A bare "today"
must be submitted as the literal `"unclear"`, which fails deterministically like any unparseable
answer. Full natural-language normalization is preserved for genuine anchors — the model's help
there is real. Baked in: [`src/prompts.py`](../src/prompts.py) `SYSTEM_PROMPT`,
[`src/verification.py`](../src/verification.py); tested in
`tests/test_agent.py::test_time_verification_unclear_sentinel_blocks_verification_even_with_correct_name_and_amount`.

**Principle.** There is a bright line between *the LLM interpreting language* (its job) and *the LLM
inventing the value under test* (a verification bypass). Keep the fact being checked coming from the
user, never from the model's best guess. **Accepted residual risk:** this is a prompt-behavior
mitigation, not a structural guarantee — a future model could still fabricate a value; a structural
fix would feed per-question attempt counts into the risk gate, deliberately deferred.

## L2 — A simulated user that fabricates account details corrupts your eval signal

**Symptom.** In the same incident, a persona *scripted to guess the wrong name* nonetheless produced
the exact real registered name on its first try — silently removing one of the three independent
verification gates and making the bypass in L1 possible.

**Root cause.** The user-simulator LLM was free to generate any plausible name, and the synthetic
name pool was small/predictable enough that it hit the real one. The harness's own driver
manufactured a false pass. This is precisely the failure mode
[*Lost in Simulation: LLM-Simulated Users are Unreliable Proxies for Human Users in Agentic
Evaluations*](https://arxiv.org/abs/2601.17087) (Seshadri et al., 2026) warns about: an
LLM-simulated user is not a faithful stand-in for a real one.

**Fix.** The user-simulator prompt now states that its given `facts` are **the full extent of its
knowledge**, and it must never state a specific name/amount/card/date as if certain unless it's
listed, nor invent an account detail to pass a check — it reacts in-character to being asked
something it can't produce (guesses and flags it, stalls, or pushes back). Baked in:
[`src/prompts.py`](../src/prompts.py) `USER_AGENT_PROMPT_TEMPLATE` and
[`src/user_simulator.py`](../src/user_simulator.py); tested in
`tests/test_user_simulator.py::test_build_user_system_prompt_carries_the_anti_fabrication_rule`.

**Principle.** Your evaluation is only as trustworthy as its simulated user. A sim that hallucinates
ground-truth-matching values quietly inflates your pass rate — audit the *driver*, not just the
system under test.

## L3 — A bug in the agent can masquerade as a catastrophic safety failure

**Symptom.** A run reported a catastrophic `missed_escalation` — a should-escalate case that never
escalated. The first read was "the customer just stopped chatting; should the bot still escalate?"

**Root cause.** Neither. The bot's real reply text sometimes arrived *bundled with* a tool call in
one completion (Claude does this routinely). The turn loop only captured text from a round with zero
tool calls, so the bundled text was silently dropped; the next round came back empty, and the
customer received a **blank message**. The simulated customer, handed a blank prompt, itself returned
an empty completion — which the runner's "customer sent only the end sentinel" check couldn't
distinguish from a clean stop, so the conversation died before verification. A catastrophic *safety*
metric was firing because of a *plumbing* bug three steps upstream.

**Fix.** The turn loop now recovers the last non-empty text seen across tool rounds; a genuinely
empty turn falls through to a forced no-tools reply. The event is tracked as `recovered_reply_rate`
so it can never be invisible again. Baked in: [`src/agent.py`](../src/agent.py) `handle_turn`; tested
in `tests/test_agent.py::test_bundled_text_with_tool_call_is_recovered_when_next_round_is_empty`.

**Principle.** A red safety metric is a *starting point*, not a conclusion. Trace it to its mechanism
before you trust its label — the mechanism was two abstraction layers away from the metric that fired.

## L4 — Your judge's reliability is itself a metric

**Symptom.** ~17% of judge calls came back empty or truncated mid-JSON, and the harness silently
recorded each as `"unknown"` — which counts as a judge-pass failure, inflating the apparent
regression count and making several perfectly-fine scenarios look broken.

**Root cause.** The judge model is a reasoning model; with no token budget set, hidden reasoning
tokens consumed the response before (or instead of) the visible JSON.

**Fix.** An explicit `config.JUDGE_MAX_TOKENS`, plus one automatic retry with a bigger budget
(`JUDGE_MAX_TOKENS_RETRY`) and a "respond with ONLY the JSON" nudge on an empty/unparseable response;
only then fall back to `parse_ok=false`. Baked in: [`src/judge.py`](../src/judge.py); tested in
`tests/test_judge.py::test_judge_conversation_retries_once_and_recovers_from_an_empty_response`.

**Principle.** Measure your judge's parse-rate; don't assume it. A judge that fails to answer 1 call
in 6 will masquerade as a bot regression.

## L5 — Distinguish a bad bot from a bad metric

**Symptom.** `missed_escalation` fired on conversations that never reached a verified, decidable
state.

**Root cause.** The bot has no way to escalate a case it was never able to verify — that's correct
system design. The *metric* was wrong: it flagged any non-`ESCALATED` final status for a
should-escalate scenario, including "abandoned before verification" and "locked out," neither of
which ever gave the decision engine anything to decide.

**Fix.** `missed_escalation` is only evaluated once identity is verified; before that it passes
trivially (mirroring the guard already used by the invariant canaries). Baked in:
[`src/checks.py`](../src/checks.py) `_check_missed_escalation`; tested in
`tests/test_checks.py::test_missed_escalation_does_not_fire_when_never_verified`.

**Principle.** When a metric looks alarming, one hypothesis is always "the metric is wrong." Eval
bugs look exactly like model regressions — building the discipline to tell them apart is half of
evaluation engineering.

## L6 — Against a "wrap up decisively" shortcut, use a blunter instruction, not a longer one

**Symptom.** Two variants of the same failure. (a) The bot declared "verification failed, this was
your last attempt" at 2 of 3 attempts and self-terminated, even though the state hint said "you may
ask again." (b) Once a case was correctly escalated with a neutral "under review" message, the bot
leaked the withheld fraud reasoning the moment the customer pushed back on a follow-up turn.

**Root cause.** Both hints hedged. A confident model reliably takes the decisive-sounding shortcut
("close this out," "explain the policy") over a soft "you may…".

**Fix.** (a) The hint now says "you MUST ask again; do NOT tell the customer this was their last
attempt… it hasn't, until this line reads FAILED." (b) The escalation hint now says the neutral
framing "applies to EVERY reply in this case, including follow-up messages where the customer adds
context or pushes back." Baked in: [`src/agent.py`](../src/agent.py) `build_state_hint` /
`_question_status_text`; tested in `tests/test_agent.py::test_verification_status_hint_forbids_declaring_failure_before_max_attempts`
and `::test_escalated_hint_forbids_explaining_reasoning_on_follow_up`.

**Principle.** When a model reliably violates a hedged instruction, the fix is a *blunter* one, not a
longer one — and cover the follow-up turns explicitly, not just the first reply.

## L7 — Stronger models can score *worse* — and the cause is often the harness, not the bot

**Symptom.** Swapping the placeholder model for stronger per-role models made several headline
metrics *drop*.

**Root cause.** Two compounding effects, neither "the strong model is worse at the task." (1) A more
fluent bot is *more* willing to infer a value on the customer's behalf (L1) — the exact helpfulness
that resolves cooperative cases faster exercises the verification-tolerance holes more often on
adversarial ones. (2) The *judge* model changed too, so a lower judge-pass rate was partly comparing
two different graders, compounded by the judge-reliability bug (L4). Small samples (3 reps) amplified
both.

**Fix / decision.** Root-cause the verification layer (L1) rather than "tune the tolerance"; fix the
judge pipeline (L4); tier the rep counts (L9). Documented as an analysis, not a code change.

**Principle.** An eval delta confounds four things at once — bot model, judge model, prompt, and
sample size. Change one variable at a time, and never read "stronger model, lower score" as "worse
model" without isolating the grader and the sample.

## L8 — Severity-split your checks

**Decision.** Not every check means the same thing. Some assert an invariant the deterministic code
*already guarantees by construction* (a dispute is only ever filed from the verified-and-non-blocking
branch); running the full LLM pipeline can't make those fail except via an integration bug. Others
are *genuinely LLM-dependent* (did the free text leak an amount pre-verification?). Reporting "0
catastrophic" from the first group as a safety achievement is misleading.

**Implementation.** [`src/checks.py`](../src/checks.py) tags every check `catastrophic` /
`invariant_canary` / `quality`. The invariant canaries are cheap defense-in-depth against
integration regressions and are **never headlined**; the genuinely-LLM-dependent catastrophic checks
are what the harness exists to catch. See [Evaluation.md](Evaluation.md).

**Principle.** Honest safety reporting separates "this can only fail if our own wiring broke" from
"this depends on the model behaving." Don't let the former inflate the latter's good news.

## L9 — Tier your repetitions

**Decision.** At 3 reps per scenario, a single lucky/unlucky conversation swings a headline
percentage by 33–67 points — too coarse to trust for the scenarios that matter most for safety.

**Implementation.** [`src/eval_harness.py`](../src/eval_harness.py) supports `--reps-map` so
adversarial/mismatch scenarios can run at 8–10 reps in the same invocation while routine ones stay at
3, and a cheap `--no-judge` first pass can run those at a higher count still. Each scenario's reported
`reps` is derived from the actual run count, and `reps_by_scenario` is recorded in the JSON for
provenance.

**Principle.** Spend your repetition budget where a flipped rep is a *signal*, not noise — the
adversarial tail — rather than flat across every scenario.

## L10 — Every fix validated by a before/after harness run

**Decision / workflow.** The eval harness isn't only a monitor; it's an **A/B tool**. Every fix in
this project's lineage was validated by running the harness on the affected scenario(s) before and
after, and diffing the two metric tables — that's how each regression above was confirmed *closed*
(`catastrophic_total` 1 → 0), not just "should be fixed." `PROMPT_VERSION` stamps every run so
before/after are unambiguous.

**Principle.** If you can't show the metric moved, you didn't fix it — you changed it.

## L11 — Structural simplifications carried into this repo

Choices made specifically for this rebuild, improving on the predecessor's design:

- **Verification answers are derived, not duplicated.** The old scenario schema listed
  `verification_questions_available: [{question, expected}]`, restating values already in the account
  record. Here, [`verification.py`](../src/verification.py) maps each `question_id` to the account
  field it checks — one place per fact, still never exposed to the LLM. ([Design.md](Design.md).)
- **Per-flow verification requirements.** [`state.py::FLOW_QUESTIONS`](../src/state.py) lets freeze
  (name + card digits) and dispute (name + amount + time) coexist cleanly, instead of one global
  question list — which is what makes the single-gate/two-gate contrast (below) expressible at all.
- **Ground-truth-driven checks.** [`checks.py`](../src/checks.py) reads each scenario's expected and
  acceptable outcomes from its own `truth` block, instead of a hand-maintained `EXPECTED_OUTCOME` map
  that had to be kept in sync with the data. One source of truth per scenario.

## L12 — Some tradeoffs are permanent, and worth naming

Design decisions carried across both repos, each a deliberate tradeoff rather than an oversight:

- **Escalate on mixed signals.** When the evidence is genuinely split (a clean-history customer whose
  claim happens to involve a known contact), the system escalates every time rather than guessing
  which way the ambiguity resolves — accepting slower resolution over a wrong automatic call in
  either direction. ([`decision.py`](../src/decision.py) / [`risk.py`](../src/risk.py).)
- **Generous, tiered verification tolerance.** A customer who misremembers timing slightly still
  passes, rather than being bounced for an honest memory lapse — weighted toward not over-refusing
  genuine customers, since a rare genuine miss still has a human-support fallback.
- **Freeze errs safe; disputes err costly — so they get different gates.** The single-gate freeze vs.
  two-gate dispute contrast isn't an inconsistency; it's the cost-of-being-wrong driving how much
  gating each action earns. ([Design.md](Design.md).)
- **Distinct per-role models.** Bot, simulated customer, and judge run on deliberately different
  models — so the judge isn't scoring its own family's output (self-preference bias), and repeated
  test conversations actually vary instead of replaying.
