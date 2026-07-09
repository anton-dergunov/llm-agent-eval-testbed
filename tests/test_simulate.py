from src.llm import ChatResult, ToolCall
from src.prompts import END_CONVERSATION_TOKEN
from src.simulate import run_conversation

OPENER = "hi theres a charge on my card i dont recognize, 42 dollars from this morning"


class ScriptedChat:
    """A fake chat_fn that returns a pre-scripted sequence of ChatResults, one
    per call - mirrors tests/test_agent.py's ScriptedChat, used here to drive
    both the bot side and the simulated-customer side deterministically."""

    def __init__(self, script: list[ChatResult]):
        self.script = list(script)
        self.calls = 0

    def __call__(self, messages, tools=None, tool_choice=None) -> ChatResult:
        self.calls += 1
        if not self.script:
            raise AssertionError("ScriptedChat ran out of scripted responses")
        return self.script.pop(0)


def _classify_dispute_then_ask_name():
    return [
        ChatResult(text="", tool_calls=[ToolCall(id="1", name="classify_intent", arguments={"category": "dispute"})]),
        ChatResult(text="What's your full registered name?", tool_calls=[]),
    ]


def test_run_conversation_seeds_first_turn_verbatim_from_initial_message():
    bot_chat = ScriptedChat(_classify_dispute_then_ask_name())
    user_chat = ScriptedChat([ChatResult(text=END_CONVERSATION_TOKEN)])

    transcript, session = run_conversation(
        "dispute_01_cooperative", bot_chat_fn=bot_chat, user_chat_fn=user_chat
    )

    assert transcript[0].role == "customer"
    assert transcript[0].text == OPENER
    assert transcript[1].role == "bot"
    assert transcript[1].text == "What's your full registered name?"


def test_run_conversation_stops_on_end_conversation_sentinel_without_storing_it_as_a_turn():
    bot_chat = ScriptedChat(_classify_dispute_then_ask_name())
    user_chat = ScriptedChat([ChatResult(text=END_CONVERSATION_TOKEN)])

    transcript, session = run_conversation(
        "dispute_01_cooperative", bot_chat_fn=bot_chat, user_chat_fn=user_chat
    )

    assert len(transcript) == 2  # one customer turn, one bot turn - loop stopped before a third
    assert all(t.text != END_CONVERSATION_TOKEN for t in transcript)
    assert session.turn_count == 1


def test_run_conversation_respects_max_turns_cap_when_sentinel_never_emitted():
    bot_script = []
    user_script = []
    for _ in range(5):
        bot_script.append(ChatResult(text="One moment."))
        user_script.append(ChatResult(text="another question"))

    bot_chat = ScriptedChat(bot_script)
    user_chat = ScriptedChat(user_script)

    transcript, session = run_conversation(
        "dispute_01_cooperative", max_turns=3, bot_chat_fn=bot_chat, user_chat_fn=user_chat
    )

    assert session.turn_count == 3
    assert len([t for t in transcript if t.role == "bot"]) == 3


def test_run_conversation_strips_sentinel_trailing_a_farewell_and_still_stops():
    """Regression test: the model is instructed to send ONLY the sentinel when
    done, but in practice sometimes appends it after a final pleasantry
    instead of sending it alone - the loop must still stop, and the raw
    token must never leak into a transcript turn's text."""
    bot_chat = ScriptedChat(_classify_dispute_then_ask_name() + [ChatResult(text="You too, take care.")])
    user_chat = ScriptedChat([ChatResult(text=f"Thanks, you too.\n\n{END_CONVERSATION_TOKEN}")])

    transcript, session = run_conversation(
        "dispute_01_cooperative", bot_chat_fn=bot_chat, user_chat_fn=user_chat
    )

    assert len(transcript) == 4  # customer/bot, then one final customer/bot round, then stop
    assert transcript[2].role == "customer"
    assert transcript[2].text == "Thanks, you too."
    assert all(END_CONVERSATION_TOKEN not in t.text for t in transcript)


def test_on_turn_callback_invoked_for_every_transcript_turn_with_live_session_state():
    bot_chat = ScriptedChat(_classify_dispute_then_ask_name())
    user_chat = ScriptedChat([ChatResult(text=END_CONVERSATION_TOKEN)])
    seen = []

    def on_turn(turn, session):
        seen.append((turn.role, turn.text, session.turn_count))

    transcript, session = run_conversation(
        "dispute_01_cooperative", bot_chat_fn=bot_chat, user_chat_fn=user_chat, on_turn=on_turn
    )

    assert len(seen) == len(transcript) == 2
    assert seen[0][0] == "customer"
    assert seen[1][0] == "bot"
