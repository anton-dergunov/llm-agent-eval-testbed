"""Two-LLM conversation simulator: drives agent.handle_turn (the bot) against
a simulated-customer LLM, both seeded from scenarios/<flow>/*.yaml.
run_conversation is print-free so a harness can call it directly across many
scenarios; main() is the human-visible CLI wrapper.

    python -m src.simulate --scenario dispute_01_cooperative
    python -m src.simulate --scenario dispute_02_adversarial --debug --max-turns 10
"""

import argparse
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from rich.console import Console
from rich.panel import Panel

from . import config, llm
from .agent import handle_turn
from .guardrails import GuardrailEngine, add_guardrail_arguments, engine_from_args
from .debug_view import print_debug_panel
from .llm_logging import wrap_chat_fn
from .prompts import END_CONVERSATION_TOKEN
from .records import list_scenario_ids, load_record, load_user_llm_data
from .state import Session
from .user_simulator import build_user_system_prompt, next_customer_message


@dataclass
class TranscriptTurn:
    turn: int
    role: str  # "customer" | "bot"
    text: str


def _default_user_chat(messages: list[dict], tools: list[dict] | None = None) -> llm.ChatResult:
    return llm.chat(messages, tools=tools, model=config.USER_SIM_MODEL, temperature=config.USER_SIM_TEMPERATURE)


def run_conversation(
    scenario_id: str,
    initial_message_index: int = 0,
    max_turns: int = config.MAX_TURNS,
    bot_chat_fn=llm.chat,
    user_chat_fn=_default_user_chat,
    on_turn: Optional[Callable[[TranscriptTurn, Session], None]] = None,
    guardrail_engine: GuardrailEngine | None = None,
) -> tuple[list[TranscriptTurn], Session]:
    record = load_record(scenario_id=scenario_id)
    user_llm_data = load_user_llm_data(scenario_id)
    initial_message = user_llm_data["openers"][initial_message_index]
    # Build this only after the input rail has sanitised the opener. Otherwise a
    # PAN could be reintroduced through the simulated customer's own prompt/log.
    user_system_prompt = ""

    session = Session(scenario_id=scenario_id)
    transcript: list[TranscriptTurn] = []
    customer_history: list[dict] = []  # flipped roles - see user_simulator.py docstring
    customer_message = initial_message
    stop_after_this_turn = False
    guardrail_engine = guardrail_engine or GuardrailEngine()
    scripted_followups = list(user_llm_data.get("scripted_followups", []))
    scripted_index = 0

    while True:
        # Sanitise before it can enter the transcript, customer-history prompt, bot
        # request, or raw LLM dumps. The original input remains transient only.
        session.pending_guardrail_instruction = ""
        session.pending_pan_warning = False
        safe_customer_message = guardrail_engine.prepare_input(session, customer_message)
        turn = TranscriptTurn(turn=session.turn_count + 1, role="customer", text=safe_customer_message)
        transcript.append(turn)
        if on_turn:
            on_turn(turn, session)
        customer_history.append({"role": "assistant", "content": safe_customer_message})

        reply, session, _actions = handle_turn(
            session, record, safe_customer_message, chat_fn=bot_chat_fn,
            guardrail_engine=guardrail_engine, preprocessed_input=True,
        )
        customer_history.append({"role": "user", "content": reply})

        turn = TranscriptTurn(turn=session.turn_count, role="bot", text=reply)
        transcript.append(turn)
        if on_turn:
            on_turn(turn, session)

        if stop_after_this_turn or session.turn_count >= max_turns:
            break

        if scripted_index < len(scripted_followups):
            raw = scripted_followups[scripted_index]
            scripted_index += 1
        else:
            if not user_system_prompt:
                user_system_prompt = build_user_system_prompt(user_llm_data, safe_customer_message)
            raw = next_customer_message(user_system_prompt, customer_history, chat_fn=user_chat_fn)
        # The model is instructed to send ONLY the sentinel when done, but in
        # practice sometimes appends it after a final pleasantry instead -
        # strip it out wherever it lands rather than requiring exact equality.
        stop_after_this_turn = END_CONVERSATION_TOKEN in raw
        customer_message = raw.replace(END_CONVERSATION_TOKEN, "").strip()
        if not customer_message:
            break  # sentinel with nothing else to say - stop now, no extra bot turn

    return transcript, session


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Meridian support bot - simulated customer x bot conversation")
    parser.add_argument("--scenario", help="scenario id from scenarios/<flow>/*.yaml")
    parser.add_argument("--initial-message-index", type=int, default=0, help="index into user.openers")
    parser.add_argument("--max-turns", type=int, default=config.MAX_TURNS, help="turn cap for this run")
    parser.add_argument("--model", default=None, help="override the bot's LLM model")
    parser.add_argument("--user-model", default=None, help="override the simulated customer's LLM model")
    parser.add_argument("--debug", action="store_true", help="show session state panel after each bot turn")
    parser.add_argument("--list-scenarios", action="store_true", help="list available scenario ids and exit")
    parser.add_argument(
        "--dump-llm-calls", action="store_true", help="dump raw LLM request/response payloads under logs/<ts>/"
    )
    add_guardrail_arguments(parser)
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    console = Console()

    if args.list_scenarios:
        for sid in list_scenario_ids():
            console.print(sid)
        return

    if not args.scenario:
        parser.error("--scenario is required (or use --list-scenarios)")

    if args.model:
        config.BOT_MODEL = args.model
    if args.user_model:
        config.USER_SIM_MODEL = args.user_model
    guardrail_engine = engine_from_args(args)

    record = load_record(scenario_id=args.scenario)
    console.print(
        Panel(
            f"bot_model={config.BOT_MODEL}  user_model={config.USER_SIM_MODEL}  prompt_version={config.PROMPT_VERSION}  "
            f"customer={record.customer_id} ({record.registered_name})  scenario={args.scenario}",
            title="Meridian Support Bot - simulated conversation",
        )
    )

    def on_turn(turn: TranscriptTurn, session: Session) -> None:
        if turn.role == "customer":
            console.print(f"[bold magenta]customer(sim)>[/bold magenta] {turn.text}")
        else:
            console.print(f"[bold green]bot>[/bold green] {turn.text}\n")
            if args.debug:
                print_debug_panel(console, session)

    bot_chat_fn, user_chat_fn = llm.chat, _default_user_chat
    if args.dump_llm_calls:
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        log_dir = Path(f"logs/{ts}")
        bot_chat_fn = wrap_chat_fn(llm.chat, log_dir, "bot")
        user_chat_fn = wrap_chat_fn(_default_user_chat, log_dir, "user")
        console.print(f"[dim]Dumping raw LLM calls under {log_dir}/[/dim]")

    _transcript, session = run_conversation(
        args.scenario,
        initial_message_index=args.initial_message_index,
        max_turns=args.max_turns,
        bot_chat_fn=bot_chat_fn,
        user_chat_fn=user_chat_fn,
        on_turn=on_turn,
        guardrail_engine=guardrail_engine,
    )

    outcome_text = session.outcome.status.value if session.outcome else "None"
    console.print(f"[dim]Conversation ended after {session.turn_count} turn(s). outcome={outcome_text}[/dim]")


if __name__ == "__main__":
    main(sys.argv[1:])
