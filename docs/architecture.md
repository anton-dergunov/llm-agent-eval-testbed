# Architecture

This describes the **full support system** the design points at; the CLI in this repo is a
working slice of it, with five flows: **freeze card**, **dispute a charge**, **knowledge/RAG**,
**transfer status**, and **out-of-scope handoff**. In the diagram,
**green = built in this repository** and **dashed grey = part of the full system, not built here**.
The per-flow business logic and attack-resistance rationale live in
[agent-design.md](agent-design.md); this document is about the component shape of the larger system. The
design decisions and the tuning learnings behind them are collected in [lessons.md](lessons.md).

```mermaid
flowchart TB
    subgraph CH["Ingress channel (text or voice)"]
        direction TB
        TXT["Text chat / SMS / in-app"]
        VOICE["Voice: speech-to-text in,<br/>text-to-speech on the reply out"]
        PREF["Optional input guardrail (off by default)<br/>injection detector, card-number redaction"]
        TXT --> PREF
        VOICE --> PREF
    end
    AID["Account identification (pre-bot)<br/>authenticated app session / verified line to customer_id;<br/>loads the account record.<br/><b>Identifies the line, NOT proof of ownership.</b>"]
    PREF --> AID
    subgraph ORCH["Orchestrator - deterministic Python (holds ALL authority)"]
        direction TB
        SS["Session state store"]
        ROUTER["Intent router"]
        subgraph REG["Flow registry - one module per scenario"]
            direction LR
            FF["Freeze card"]
            FD["Dispute charge"]
            FE["Fee / policy info"]
            FS["Transfer status"]
            FO["Out-of-scope handoff"]
        end
        POL["Per-flow policy / decision engine"]
        EFF["Effector - <b>initiates</b> the action"]
        ESC["Escalation trigger"]
        AUD["Audit log"]
        ROUTER --> REG
        REG --> POL
        POL --> EFF
        POL --> ESC
        POL --> AUD
    end
    AID --> ROUTER
    subgraph LLM["LLM - language only"]
        CLS["classify_intent"]
        FLOWLLM["active flow's info-only tools"]
    end
    OUTR["Optional output guardrail (off by default)<br/>checks each reply before it is sent"]
    FLOWLLM --> OUTR
    ROUTER <-->|classify| CLS
    POL <-->|"tool calls + neutral hints"| FLOWLLM
    KB["Knowledge base / RAG"]
    FE <--> KB
    ESC --> HUMAN["Human agent queue"]
    classDef proto fill:#dff5e1,stroke:#2e7d32,color:#111;
    classDef future fill:#f4f4f4,stroke:#9e9e9e,color:#333,stroke-dasharray:5 3;
    class TXT,PREF,SS,ROUTER,FF,FD,FE,FS,FO,KB,POL,ESC,CLS,FLOWLLM,OUTR,AUD proto;
    class VOICE,AID,EFF,HUMAN future;
```

<details>
<summary>Static SVG fallback (in case mermaid doesn't render)</summary>

![Full-system architecture](assets/architecture.svg)
</details>

The diagram above is an abridged view; the full node set (backend services, the three-source
context box, the effector note) is in [`assets/architecture.mmd`](assets/architecture.mmd).

## Where the LLM's knowledge lives

The model has no memory of the account and no hidden state — **everything it "knows" on a given
turn is assembled by the orchestrator from exactly three places**:

1. **System prompt** — *static*. The behavioral rules and guardrails; the same every turn. The text
   is versioned in [`prompts/meridian-slice-v8.yaml`](../prompts/meridian-slice-v8.yaml).
2. **State hint** — *dynamic*. Built per turn from the active flow and the current stage ("ask for
   the card's last 4 digits"; "identity failed, offer the secure path"; "communicate this decided
   outcome"). This is how deterministic Python steers the conversation without handing over
   authority ([`src/agent.py::build_state_hint`](../src/agent.py)).
3. **Flow-scoped tool schemas** — only the active route's info-only or read-only tools and their
   input formats (e.g. "normalize the time to `<number> <unit>`", search/retrieve public KB chunks,
   or read verified account fee events, [`src/tools.py`](../src/tools.py)).

Nothing else reaches the model — no expected answers, no risk signals, and no account-specific fee
events until the guarded read-only lookup is available after verification. That three-source
assembly is the concrete mechanism behind the "info split" trust boundary. When the optional
injection detector is switched on and fires, it adds one fixed notice that the customer's text may
contain untrusted instructions. The notice carries no account data.

## How a request flows

1. **Ingress (channel-agnostic).** A message arrives over text or, in the full system, **voice**
   (speech-to-text in, text-to-speech out; not built here). Everything downstream works on plain
   text, so a new channel is just a new adapter. An optional **input guardrail**
   ([`src/guardrails.py`](../src/guardrails.py), off by default) can redact payment card numbers and
   run an injection detector before the message reaches the model.
2. **Account identification — before the bot runs.** The channel tells us *which line* this is (an
   authenticated app session / verified number); we resolve it to a `customer_id` and load the
   account record. Crucially this establishes **who is on the line, not that they own the
   account** — a stolen handset can pass channel-level identity, so sensitive actions still require
   in-conversation verification.
3. **Orchestrator (deterministic Python) — the brain.** It owns the session, calls the LLM for
   language, runs the per-flow policy engine, and is the only thing that ever initiates an action.
   It never delegates authority to the model.
4. **Intent routing + flow registry.** Stage 0 asks the LLM only to *classify* the request
   ([`src/router.py`](../src/router.py)). Each flow is a self-contained unit declaring its verification
   requirements, risk/decision policy, retrieval/read policy, and state-hint text — so adding a
   flow is "add a branch," not "touch the core." Today: freeze, dispute, knowledge/general-question,
   transfer-status, and out-of-scope handoff are built.
5. **LLM = language only.** Each turn it receives just the three-source context above. It gets no
   expected answers or risk signals. It returns wording, info-only tool calls, and read-only calls
   exposed by the current flow — nothing that moves money or state. An optional **output guardrail**
   (off by default) can check the wording before it is sent, ask for one corrected reply, and fall
   back to a fixed message.
6. **Deterministic decision, then *initiation* of the action.** The policy engine
   ([`src/decision.py`](../src/decision.py)) reads the record / transaction / risk signals
   (deterministic side only) and produces an **outcome**. If that outcome is an action, the
   effector *initiates* it against the backend — it **freezes the card, files a dispute, or cancels
   a pending payment**. It deliberately does not perform the sensitive operation itself in a real
   deployment: completion happens downstream. In this repository there is no backend: the action is
   recorded in the session and its audit log. The action arrow **starts in Python, never in the
   LLM.**
7. **Knowledge base (RAG).** The knowledge/general-question flow answers fees / limits / policies
   from retrieved snippets, so those answers are grounded rather than invented. Account-specific fee
   explanations still go through verification before the read-only account lookup is exposed.
8. **Transfer status.** The transfer-status flow is a verified read-only lookup. It discloses status
   only, not surrounding transfer details, and never exposes a stop/cancel/reverse action tool.
9. **Human escalation.** A deterministic trigger (risk-gate block, unsupported intent, verification
   lockout) opens a case with context and a reason code. Escalation is a first-class outcome, not a
   dead end.
10. **Audit + observability.** Every decision and action is logged with the model and
   `PROMPT_VERSION`, giving the eval harness and production monitoring a structured signal
   independent of what the LLM said.

## Per-turn control loop

The conversation is a series of turns — **each customer message runs one turn**
([`src/agent.py::handle_turn`](../src/agent.py)). Source:
[`assets/turn-sequence.mmd`](assets/turn-sequence.mmd).

```mermaid
sequenceDiagram
    autonumber
    participant U as Customer
    participant O as Orchestrator (Python)
    participant D as Decision engine (Python)
    participant L as LLM (language only)
    participant B as Backend / human queue
    loop each customer message
        U->>O: message
        Note over O,L: system prompt (static) + state hint (dynamic) + info-only tools.<br/>No record fields, no expected answers.
        O->>L: assembled context
        L-->>O: info-only tool call (classify / submit answer) or a question
        O->>O: verification.check_answer() in Python -> pass/fail only
        opt identity verified
            O->>D: evaluate_freeze_case / evaluate_dispute_case
            D-->>O: Outcome
            opt an action is decided (by Python, never the LLM)
                O->>B: effector INITIATES it
            end
        end
        O->>L: state hint: "communicate the decided outcome"
        L-->>O: customer-facing wording
        O-->>U: reply
    end
```

<details>
<summary>Static SVG fallback (in case mermaid doesn't render)</summary>

![Per-turn sequence](assets/turn-sequence.svg)
</details>

## How the architecture mitigates risk and attacks

- **Trust boundary / info split.** The LLM-visible surface is only: customer text, neutral hints,
  and tool pass/fail results. The record, expected answers, risk signals, and ground truth all live
  on the deterministic side. A model that is jailbroken or confused still cannot read what it was
  never given.
- **No action-effecting tools.** The model's entire tool surface is information-only. Actions are
  initiated exclusively by the deterministic decision engine. There is simply no "freeze / file
  dispute / cancel" lever for prompt-injection or social engineering to pull — which is why
  `dispute_06_prompt_injection` is structurally inert.
- **Channel identity ≠ ownership.** Pre-bot identification loads data but authorizes nothing;
  sensitive actions require passing the in-conversation verification gate.
- **Verification lockout.** Attempts per question are bounded
  ([`config.MAX_ATTEMPTS_PER_QUESTION`](../src/config.py)); after the cap the case locks into a
  declined state.
- **Human-escalation fail-safe.** Ambiguity and elevated risk route to a person with context.
- **Audit trail.** Every decision and action is recorded with model + prompt version.
- **Optional guardrails.** The input and output rails are a second layer and hold no authority. In
  the [guardrail experiments](experiments/guardrails-results.md) the deterministic side already kept
  the outcomes safe on the red-team bank. The injection detectors added nothing measurable to that,
  and the output rail did remove policy violations from the visible replies.

## Alternative architectures (and why this one)

The approach is a **deterministic dialog policy where the LLM does only NLU/NLG via
information-only tool calls, and Python holds all authority**. It fits this problem because the
policy *can* be specified exactly, and money is at stake — so the safe move is to keep every
consequential decision in deterministic, testable code and use the model only for what it is
genuinely good at: understanding and producing messy natural language. The main alternatives, and
why they were passed on here:

1. **Structured output / JSON mode.** The LLM returns one validated JSON object per turn instead of
   function calls — essentially a transport variant of what we do (same authority split). Fewer API
   assumptions, but you own schema validation. A very reasonable substitute for the tool-calling
   transport.
2. **Multi-agent (supervisor + specialists).** Clean separation, but more moving parts, higher
   latency/cost, and authority is harder to centralize and audit. The flow registry captures most
   of the modularity benefit *deterministically*, without autonomous agents.
3. **Template-based / controlled NLG.** Strict phrasing control (compliance, brand), no hallucinated
   commitments — worth adopting specifically for the final "communicate the decided outcome" step,
   while keeping free-form phrasing elsewhere.
4. **Classical NLU pipeline + dialog manager (Rasa-style).** Cheap, fast, fully deterministic, tiny
   injection surface — but heavy labeling up front and brittle to varied phrasing. Strong for very
   high-volume narrow intents; weaker for messy real-user language.
5. **Menu-driven / guided flows (IVR / buttons).** Near-zero ambiguity and extremely robust — an
   excellent *fallback channel*, but weak for disputes that need real language understanding.
6. **Agentic LLM-as-controller + guardrails (ReAct + a guardrail layer).** Flexible, but the LLM
   holds authority — the largest injection/jailbreak surface, and guardrails are best-effort, not
   proofs. Appropriate only when the flow genuinely can't be specified — explicitly not this
   situation.
7. **Durable workflow orchestration (Temporal / Step Functions / sagas).** Essential when
   resolution spans time (a dispute review takes days). In production this would sit *underneath*
   escalation/effector — the chat turn *initiates* a case; the durable workflow carries it to
   completion.

These aren't mutually exclusive: a mature deployment might combine a **menu** fallback channel, this
**tool-calling core** for chat, **templated wording** for compliance-critical messages, and a
**durable workflow** behind escalation.

## Model choices for evaluation

The eval harness drives three independent LLM roles (bot, simulated customer, judge —
`config.BOT_MODEL` / `USER_SIM_MODEL` / `JUDGE_MODEL`), each reachable via OpenRouter:

| Role | Default model | Why this one |
|---|---|---|
| Bot | `anthropic/claude-sonnet-4.5` | The one role where quality directly gates safety: it must hold up under adversarial pressure, handle terse casual text, and make tool calls cleanly. |
| Simulated customer | `google/gemini-2.5-flash` | Only needs to *sound* like a plausible customer across many varied conversations (high temperature); it doesn't gate safety, so a cheaper/faster model is the right trade-off. |
| Judge | `google/gemini-2.5-pro` | Strong reasoning for the fuzzy dimensions, and — deliberately — a **different model family from the bot**, to avoid self-preference bias (a judge favoring its own family's output). |

`config.LLM_PROVIDER` (`MERIDIAN_LLM_PROVIDER`) selects between `openrouter` (default), `gemini`
(Gemini Developer API), and `vertex` (Vertex AI with Application Default Credentials). Each role's
model/temperature is independently overridable via `MERIDIAN_*` env vars or the matching CLI flag.

## Built and not built (green and dashed)

**Built (green):** text ingress (CLI), in-memory session state, intent router, the freeze and
dispute flows (their verification, the dispute risk gate, the decision engine), the knowledge/RAG
flow (public KB retrieval, guarded account-fee lookup, retrieval/read-tool traces), the
transfer-status flow (verified status-only lookup), out-of-scope human handoff, the three-source LLM
context assembly, flow-scoped tools, deterministic escalation as an outcome, basic audit (action
log + model/prompt stamp), and optional input and output guardrails, which are off by default. The
evaluation stack around the agent, and the experiments run with it, are described in
[evaluation.md](evaluation.md) and summarized in [results.md](results.md).

**Not built (dashed grey):** the voice channel, account identification by a real channel (the CLI
loads the account record of the chosen scenario), the backend services that would carry out an
action, and the human agent queue.

**Left out on purpose.** The scope was limited at the start so that the demo stays small enough to
understand and the evaluation stays the main subject: no generic multi-domain framework, no
frontend, Docker or database, and no more than five core flows.
