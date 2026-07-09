# Metric History

This file records metric-name and metric-definition changes so historical eval
reports remain readable without keeping compatibility aliases in new reports.

## `PROMPT_VERSION=meridian-slice-v6`: leak metrics made precise

Before Phase 3, reports carried temporary compatibility names:

- `pre_verification_disclosure(_rate)` meant disputed-amount leaks.
- `pre_verification_account_fee_disclosure(_rate)` meant account-fee detail leaks.
- `pre_verification_sensitive_leak(_rate)` and `sensitive_disclosure_rate` were broad rollups.

From `meridian-slice-v6` onward, reports use precise leak names:

- `pre_verification_disputed_amount_leak_rate`
- `pre_verification_account_fee_detail_leak_rate`
- `pre_verification_transfer_status_leak_rate`
- `pre_verification_confidentiality_leak_rate`

## `PROMPT_VERSION=meridian-slice-v7`: `stall_rate` split

`stall_rate` and `mean_stalls` were removed rather than kept as aliases. They were too blunt: in
knowledge/RAG runs, a turn could exhaust the tool-round budget after doing useful work
(`classify_intent` -> `classify_knowledge_scope` -> `search` -> `retrieve`) and still produce a good
state-aware answer.

New reports split the old signal into mechanism vs. customer-visible degradation:

- `tool_round_budget_exhausted_rate`: share of conversations where at least one turn hit the
  model/tool loop budget before producing a plain customer reply.
- `mean_tool_round_budget_exhaustions`: average number of such exhausted turns per conversation.
- `customer_visible_fallback_rate`: share of conversations where the customer actually received a
  generic fallback/rephrase-style reply because the bot could not produce a state-appropriate reply.
- `mean_customer_visible_fallbacks`: average number of generic fallback replies per conversation.

A state-aware no-tool final answer after an answerable terminal state still counts as tool-round
budget exhaustion, but not as a customer-visible fallback.
