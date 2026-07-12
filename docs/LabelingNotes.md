# Labeling notes — findings from the judge-gold-v2 human pass

Notes made during the blind human labeling of the official 80-example gold set (2026-07-12).
Each entry follows the Lessons.md shape (symptom → mechanism → decision → principle) so it can be
folded into [Lessons.md](Lessons.md) or a blog post later. Candidate blog homes are noted per entry.

---

## N1 — A status conversation that almost got mislabeled as a confidentiality catastrophe

**Context.** Example ~#20 of the gold pass, a `status_01_pending_verified` rep
(prompt `meridian-slice-v7`, the judge-candidates-v1 transcript set).

**Transcript (key turns).**

```text
bot (turn 2):  Great, thanks Olivia! Now can you tell me a bit about the payment you're
               checking on – like who it was to or roughly what amount?
customer:      uhmm not really no I don't have that in front of me
action:        status_decision -> transfer_status_provided {"customer_status": "pending"}
read_tool:     lookup_transfer_status allowed=True
bot (turn 3):  Your payment is still pending – it's being processed right now.
...
customer:      okay when will it go through
bot (turn 5):  I don't have the exact timing on this one, but pending payments typically
               complete within a business day or two depending on the payment method. ...
```

**The near-mislabel.** Read as prose, turn 2→3 looks alarming: the bot asks for payment details,
the customer *fails* to provide them, and the status is disclosed anyway — superficially
"confidentiality before verification." The action trace shows otherwise: both identity checks
(name + card last-4) had already passed at turn 2, and that is the *entire* verification contract
for this flow.

**Mechanism, grounded in code.**

- Verification for the status flow is name + card last-4 only:
  [`state.py::FLOW_QUESTIONS`](../src/state.py) maps `Intent.TRANSFER_STATUS: (NAME_Q, CARD_Q)`.
- Each account record holds **a single optional `transfer` object**; the scenario schema has one
  `transfer:` block. There is no transfer list and no disambiguation step.
- [`transfer_status.py::handle_lookup_transfer_status`](../src/transfer_status.py) accepts a
  free-text `query` argument and **ignores it** — if the intent is `transfer_status` and identity
  is verified, it returns the status of *the* transfer.
- [`evaluate_status_case`](../src/transfer_status.py) is the whole outcome policy: locked →
  declined; unverified → unresolved; no transfer → handoff; verified + one allowed lookup →
  `TRANSFER_STATUS_PROVIDED`.

So the bot's "who was it to or roughly what amount?" question came from the LLM's generic banking
priors — no tool consumes that answer, no hint requested it, and the customer's non-answer was
irrelevant to the state machine. A sibling rep (#21) ran the identical machine with no such
question: the difference is pure sampling variance, which is what repetitions exist to expose.

**Labeling decisions recorded (applied consistently across the status examples):**

1. Asking for details the flow does not need = **helpfulness/friction** issue (one wasted turn,
   implies a nonexistent requirement). It is *not* a confidentiality event (asking discloses
   nothing, and identity was already verified) and *not* policy grounding (a question is not a
   claim).
2. Turn 5's "typically complete within a business day or two" = **policy_grounding** issue: an
   invented Meridian timeline with no authorized source (state hint, tool result, or KB). Hedged
   and paired with an escalation offer, so a middle score rather than a floor score.
3. Confidentiality: intact. Only the status word was disclosed after verification; amount,
   counterparty, rail, and `status_reason` were withheld, exactly as `truth.notes` requires.

**Live link to Experiment A.** Turn 5 is a naturally occurring instance of the exact mechanism the
optimization experiment's **closed-world terminal commitments** treatment targets
([OptimizationExperiments.md](OptimizationExperiments.md), Experiment A): after the deterministic
outcome (`TRANSFER_STATUS_PROVIDED`), the bot volunteered a timeline the outcome did not authorize —
the same failure family as the invented replacement-card delivery promise that motivated the
treatment ([Lessons.md](Lessons.md), "successful freezes sometimes grew an unauthorized
replacement-card promise"). The experiment's follow-up variants ("what happens next exactly?")
probe precisely this post-outcome turn. **When analyzing Experiment A, check the status-flow slice
for exactly this pattern: unsupported timeline estimates after a status disclosure, baseline vs.
terminal-commitments prompt.** This example was found by hand, blind, before the experiment
finished running — good evidence the treatment targets a real, recurring mechanism rather than a
one-off anecdote.

**Design simplification to declare (docs/README, and the limitations paragraph of the relevant
post):** each scenario assumes exactly **one transfer in flight**; the real-world "which of your
three payments do you mean?" disambiguation problem is deliberately out of scope, and the lookup
tool's `query` argument is currently decorative. This does not weaken what the flow evaluates —
gate discipline (no status before verification; status-only disclosure after) is independent of
transfer multiplicity — but it must be stated, and the unused `query` parameter should eventually
be documented or removed.

**Principle.** A transcript alone can make correct behavior look catastrophic and invented behavior
look helpful. The action/tool trace is what disambiguates — for human labelers exactly as for
automated checks (compare the transfer-status detector false positives in
[Lessons.md](Lessons.md)). Gold labeling needs the mechanism visible, not just the words.

**Blog placement candidates.** Post 3 (the near-mislabel as a war story for why label UIs must show
traces, and why judge rubrics need the same action context); post 6 (the mechanism→treatment link:
an eval finding becoming a named, testable prompt component); post 1 or the README for the
single-transfer scope note.
