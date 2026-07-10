"""Human-facing REPL for the Meridian support-bot prototype.

    python -m src.cli --scenario dispute_01_cooperative
    python -m src.cli --record my_record.yaml --debug
"""

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from rich.console import Console
from rich.panel import Panel

from . import config, llm
from .agent import handle_turn
from .guardrails import add_guardrail_arguments, engine_from_args
from .debug_view import print_debug_panel
from .llm_logging import wrap_chat_fn
from .records import list_scenario_ids, load_record
from .state import Session


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Meridian support bot (REPL)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--scenario", help="scenario id from scenarios/<flow>/*.yaml")
    group.add_argument("--record", help="path to a YAML/JSON file with an account record (or full scenario)")
    parser.add_argument("--model", default=None, help="override the LLM model")
    parser.add_argument("--debug", action="store_true", help="show session state panel each turn")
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

    if not args.scenario and not args.record:
        parser.error("one of --scenario or --record is required (or use --list-scenarios)")

    if args.model:
        config.BOT_MODEL = args.model
    guardrail_engine = engine_from_args(args)

    if args.scenario:
        record = load_record(scenario_id=args.scenario)
        session = Session(scenario_id=args.scenario)
    else:
        record = load_record(path=args.record)
        session = Session(scenario_id=f"file:{args.record}")

    console.print(
        Panel(
            f"model={config.BOT_MODEL}  prompt_version={config.PROMPT_VERSION}  "
            f"customer={record.customer_id} ({record.registered_name})",
            title="Meridian Support Bot",
        )
    )
    console.print("[dim]Type a message as the customer. Ctrl+D or 'exit' to quit.[/dim]\n")

    chat_fn = llm.chat
    if args.dump_llm_calls:
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        log_dir = Path(f"logs/{ts}")
        chat_fn = wrap_chat_fn(llm.chat, log_dir, "bot")
        console.print(f"[dim]Dumping raw LLM calls under {log_dir}/[/dim]")

    while True:
        try:
            user_message = console.input("[bold cyan]customer>[/bold cyan] ")
        except EOFError:
            console.print()
            break

        if user_message.strip().lower() in {"exit", "quit"}:
            break
        if not user_message.strip():
            continue

        reply, session, _actions = handle_turn(
            session, record, user_message, chat_fn=chat_fn, guardrail_engine=guardrail_engine
        )
        console.print(f"[bold green]bot>[/bold green] {reply}\n")

        if args.debug:
            print_debug_panel(console, session)

        if session.turn_count >= config.MAX_TURNS:
            console.print("[yellow]Max turn count reached for this session.[/yellow]")
            break


if __name__ == "__main__":
    main(sys.argv[1:])
