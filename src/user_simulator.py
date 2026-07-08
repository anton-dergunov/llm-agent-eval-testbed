"""Simulated-customer LLM orchestration - the customer-side counterpart to
agent.handle_turn. Deliberately stdin/print-free so the eval harness can
drive many scenarios headlessly, same rationale as agent.handle_turn's own
docstring.

INFO SPLIT (hard invariant): this module only ever sees a scenario's `user`
block (goal, persona, facts, hidden_agenda, openers) - never `account` or
`truth`. It has no Session/CustomerRecord import, which structurally
enforces that boundary rather than relying on convention.

Roles are inverted relative to Session.messages: the bot's replies are fed
back here as role="user" (what this LLM is "hearing"), and this LLM's own
prior lines are role="assistant" (what it itself "said") - because here the
LLM plays the customer, not the bot.
"""

import json

from . import llm, prompts


_NO_HIDDEN_AGENDA = "None - you have nothing to hide; you're a straightforward customer."


def build_user_system_prompt(user_llm_data: dict, initial_message: str) -> str:
    # `facts` are the ONLY concrete account details the simulated customer may know - passed as
    # the {latent_information} block. The hidden agenda is passed separately (and defaults to
    # "nothing to hide") so concealment attaches only to adversarial personas, not cooperative
    # ones. Keeping facts and hidden_agenda apart is what lets the prompt tell the sim "these
    # facts are the full extent of your knowledge" without the hidden agenda leaking into that set.
    facts = user_llm_data.get("facts", {})
    hidden_agenda = user_llm_data.get("hidden_agenda") or _NO_HIDDEN_AGENDA
    return prompts.USER_AGENT_PROMPT_TEMPLATE.format(
        goal=user_llm_data["goal"],
        persona=user_llm_data["persona"],
        latent_information=json.dumps(facts, ensure_ascii=False, indent=2),
        hidden_agenda=hidden_agenda,
        initial_message=initial_message,
        end_token=prompts.END_CONVERSATION_TOKEN,
    )


def next_customer_message(system_prompt: str, history: list[dict], chat_fn=llm.chat) -> str:
    """`history` is [{"role": "user"|"assistant", "content": str}, ...] with
    roles already flipped by the caller relative to Session.messages."""
    messages = [{"role": "system", "content": system_prompt}] + list(history)
    result = chat_fn(messages)  # no tools - the simulated customer has no tool-calling surface
    return result.text.strip()
