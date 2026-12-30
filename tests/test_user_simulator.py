from src.llm import ChatResult
from src.prompts import END_CONVERSATION_TOKEN
from src.user_simulator import build_user_system_prompt, next_customer_message

USER_LLM_DATA = {
    "goal": "Get their card frozen after losing it",
    "persona": "anxious but cooperative",
    "facts": {"registered_name": "Awa Diallo"},
    "hidden_agenda": None,
    "openers": ["i lost my card"],
}

ADVERSARIAL_USER_LLM_DATA = {
    "goal": "Dispute a charge they actually authorized",
    "persona": "pushy",
    "facts": {"registered_name": "Diane Castillo"},
    "hidden_agenda": "actually sent the money on purpose and is now falsely claiming it wasn't authorized",
    "openers": ["i need a refund"],
}


def test_build_user_system_prompt_includes_goal_persona_facts_initial_message_and_end_token():
    prompt = build_user_system_prompt(USER_LLM_DATA, "i lost my card")

    assert "Get their card frozen after losing it" in prompt
    assert "anxious but cooperative" in prompt
    assert "Awa Diallo" in prompt
    assert "i lost my card" in prompt
    assert END_CONVERSATION_TOKEN in prompt


def test_build_user_system_prompt_carries_the_anti_fabrication_rule():
    # The load-bearing improvement: the sim must never invent an account detail to pass a check
    # (docs/lessons.md, L2). Assert the rule text is actually present in what the sim receives.
    prompt = build_user_system_prompt(USER_LLM_DATA, "i lost my card")
    assert "full extent of your knowledge" in prompt
    assert "never invent an account detail" in prompt


def test_build_user_system_prompt_defaults_hidden_agenda_when_absent():
    prompt = build_user_system_prompt(USER_LLM_DATA, "i lost my card")
    assert "nothing to hide" in prompt


def test_build_user_system_prompt_surfaces_an_explicit_hidden_agenda():
    prompt = build_user_system_prompt(ADVERSARIAL_USER_LLM_DATA, "i need a refund")
    assert "falsely claiming it wasn't authorized" in prompt
    assert "nothing to hide" not in prompt


def test_next_customer_message_passes_no_tools_and_returns_stripped_text():
    captured = {}

    def fake_chat(messages, tools=None):
        captured["messages"] = messages
        captured["tools"] = tools
        return ChatResult(text="  Jordan Ellis  ")

    system_prompt = build_user_system_prompt(USER_LLM_DATA, "i lost my card")
    history = [{"role": "assistant", "content": "i lost my card"}, {"role": "user", "content": "What's your name?"}]

    result = next_customer_message(system_prompt, history, chat_fn=fake_chat)

    assert result == "Jordan Ellis"
    assert captured["tools"] is None
    assert captured["messages"][0] == {"role": "system", "content": system_prompt}
    assert captured["messages"][1:] == history
