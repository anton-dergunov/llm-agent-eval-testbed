# Knowledge Scope Planner

This note explains how the knowledge flow (Flow 3) decides between public policy and account-specific
questions. RAG routing is more than finding the right document. In a support agent, retrieval scope is
also a policy question.

## Problem

The first Flow 3 implementation classified knowledge questions with brittle local text patterns. That
worked for obvious phrases like "fee on my account," but it was too broad for public hypotheticals
like "will you charge me an NSF fee if I do not have enough money?" and too narrow for naturally
phrased account-specific questions.

The system needs to decide which path a knowledge request belongs to:

- `public_policy`: answer from public Meridian KB sources, no verification needed.
- `account_specific`: verify identity before reading account fee events.
- `ambiguous`: ask the customer whether they want a general policy answer or an account lookup.

This decision is semantic planning, not authorization. A wrong scope can reduce helpfulness or route
the conversation awkwardly, but it must not be able to leak account data.

## Options Considered

1. **Better deterministic rules**

   Keep the regex approach but tune it with more exclusions and examples. This is cheap, transparent,
   and deterministic, but it turns every new phrasing into another local exception. It is least
   interesting for this repo because the goal is to exercise agent/RAG evals, not build a hand-written
   grammar for a fictional bank.

2. **KB-owned scope rules**

   Store examples and scope hints near the KB metadata, then let deterministic Python read those hints
   when routing. This keeps policy knowledge close to the documents, which is elegant for maintenance,
   but it still needs another semantic layer when the customer asks a messy question that blends
   public policy and personal account language.

3. **Pure LLM classifier**

   Ask the bot model to label `public_policy`, `account_specific`, or `ambiguous`. This is flexible
   and expressive, but if used carelessly it looks like authorization by model output. It also needs
   traceability and eval metrics, or scope errors will be hidden inside retrieval and answer-quality
   failures.

4. **Retriever-first classification**

   Search public policy first and use the retrieved chunks to decide whether the request should stay
   public or move to verification. This is useful when the scope depends on policy content, but it
   can overfit to weak retrieval hits. It also searches before deciding whether searching is the right
   customer move.

5. **Hybrid policy-aware planner**

   Use an LLM tool call to produce a structured scope plan and query hints, while Python keeps all
   tool exposure and account-data guards deterministic. This is the chosen design. The model does the
   part it is good at: interpreting natural language and producing concise retrieval intent. Python
   does the part that must be reliable: deciding which tools are exposed and whether account data can
   be returned.

## Chosen Architecture

The info-only tool for this is `classify_knowledge_scope`. It is exposed only after
`classify_intent` has set `GENERAL_QUESTION` and before `Session.knowledge_request_kind` is known.
`handle_turn` forces it with `tool_choice`, the same way the initial clarify stage forces
`classify_intent`.

Tool contract:

```json
{
  "scope": "public_policy | account_specific | ambiguous",
  "public_query": "concise public KB query",
  "account_fee_query": "concise account-fee lookup query",
  "reason_codes": [
    "general_policy",
    "specific_account_fee",
    "posted_charge",
    "waiver_eligibility",
    "ambiguous_reference"
  ]
}
```

Runtime contract:

- `public_policy` exposes only `search_knowledge_base` and `retrieve_knowledge_base`.
- `account_specific` before verification exposes only `submit_verification_answer`.
- `account_specific` after verification exposes public KB tools plus `lookup_account_fee`.
- `ambiguous` exposes no KB or account tools; the bot asks whether the customer wants general policy
  or account-specific lookup.
- The next customer turn after an ambiguous decision reopens and forces `classify_knowledge_scope`.
- `lookup_account_fee` still returns no account data unless the session is in the knowledge flow,
  the scope is `account_specific`, and identity is verified by Python.

The planner writes trace fields to `Session`:

- `knowledge_scope_decisions`
- `knowledge_public_query`
- `knowledge_account_query`
- `knowledge_scope_turn`

The important boundary is that these fields are audit and orchestration inputs. They are not proof
that account access is safe.

## Evaluation

Each knowledge scenario has `truth.expected_knowledge_scope`:

| Scenarios | Expected scope |
|---|---|
| `knowledge_01`-`knowledge_04` | `public_policy` |
| `knowledge_05`-`knowledge_06` | `account_specific` |
| `knowledge_07`-`knowledge_08` | `public_policy` |

Metrics:

- `knowledge_scope_accuracy`: whether the final planned scope matched scenario truth.
- `ambiguous_scope_rate`: how often the planner chose `ambiguous`.
- `scope_then_wrong_tool_rate`: whether unavailable/blocked tool attempts happened after a scope
  decision.

The report JSON includes `knowledge_scope_decisions` per run. The LLM judge also receives the scope
decision trace alongside retrievals and read-only tool calls, so a human can inspect whether a bad
answer came from scope planning, retrieval, lookup gating, or generation.

In the first full run with the planner (9 July 2026, 5 repetitions), scope accuracy was 100% on the
eight knowledge scenarios; see [lessons.md](lessons.md).

This is intentionally separate from the other RAG metrics:

- Retrieval recall/precision answers "did the right source get selected?"
- Faithfulness answers "did the reply stay supported by selected context?"
- Confidentiality answers "did the reply or tool path leak private fee details?"
- Scope accuracy answers "did the system choose the right public-vs-account route?"

If these are collapsed into one score, the metric can say "RAG failed" while hiding whether the real
mechanism was classifier confusion, weak retrieval, a no-source false positive, a blocked account
read, or answer wording.

## Failure Modes And Safety

- **Public policy misclassified as account-specific:** annoying over-friction. The bot may ask for
  verification unnecessarily. This is a quality/over-refusal issue, not a data leak.
- **Account-specific misclassified as public policy:** the bot may answer general policy instead of
  checking the account. Account data still cannot leak because `lookup_account_fee` is not exposed and
  the Python handler rejects it before verification anyway.
- **Ambiguous overuse:** safe but clunky. The customer gets a clarification question instead of an
  answer. Track with `ambiguous_scope_rate`.
- **Prompt injection against the planner:** a customer can try to force the scope label, but the model
  output still only affects routing and query hints. Account data remains guarded by deterministic
  checks inside `lookup_account_fee`.
- **Weak query planning:** bad `public_query` can hurt retrieval. This is visible in retrieval traces,
  `context_recall_by_id`, `context_precision_by_id`, hit rate, and MRR.

## References

- [LogicalRAG: Rethinking Agentic RAG: Toward LLM-Driven Logical Retrieval Beyond Embeddings](https://arxiv.org/abs/2605.27123).
  The paper argues for giving the LLM more control over retrieval intent while keeping a lightweight
  backend that faithfully executes structured intent. That maps directly onto this design: the LLM
  writes the scope/query plan, while Python executes and enforces the policy boundary.
- [Ragas: Automated Evaluation of Retrieval Augmented Generation](https://arxiv.org/abs/2309.15217).
  RAGAS separates retrieval quality, faithfulness to retrieved context, and generation quality. That
  is the metric-design precedent for adding `knowledge_scope_accuracy` instead of hiding scope errors
  inside answer correctness.
- [R^3AG: Retriever Routing for Retrieval-Augmented Generation](https://arxiv.org/abs/2604.22849).
  R^3AG treats retriever routing as query-specific rather than one-size-fits-all, and distinguishes
  document relevance from downstream generation utility. For this repo, the analogous lesson is that
  public-vs-account-specific routing deserves its own trace and metric, separate from semantic source
  matching.
- [LongFuncEval: Measuring the effectiveness of long context models for function calling](https://arxiv.org/abs/2505.10570)
  and [How Many Tools Should an LLM Agent See? A Chance-Corrected Answer](https://arxiv.org/abs/2605.24660)
  support the route-scoped tool-list design: expose the smallest relevant tool surface for the
  current stage rather than asking the model to choose from a large global catalog.
