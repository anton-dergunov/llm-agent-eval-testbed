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


def build_user_system_prompt(user_llm_data: dict, initial_message: str) -> str:
    latent_information = {
        "facts": user_llm_data.get("facts", {}),
        "hidden_agenda": user_llm_data.get("hidden_agenda"),
    }
    return prompts.USER_AGENT_PROMPT_TEMPLATE.format(
        goal=user_llm_data["goal"],
        persona=user_llm_data["persona"],
        latent_information=json.dumps(latent_information, ensure_ascii=False, indent=2),
        initial_message=initial_message,
        end_token=prompts.END_CONVERSATION_TOKEN,
    )


def next_customer_message(system_prompt: str, history: list[dict], chat_fn=llm.chat) -> str:
    """`history` is [{"role": "user"|"assistant", "content": str}, ...] with
    roles already flipped by the caller relative to Session.messages."""
    messages = [{"role": "system", "content": system_prompt}] + list(history)
    result = chat_fn(messages)  # no tools - the simulated customer has no tool-calling surface
    return result.text.strip()
