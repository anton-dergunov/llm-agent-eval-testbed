"""Shared rich-console rendering of Session state, used by both the human
REPL (src/cli.py) and the simulated-conversation runner (src/simulate.py)."""

from rich.console import Console
from rich.table import Table

from .state import Session


def print_debug_panel(console: Console, session: Session) -> None:
    table = Table(title=f"session state (turn {session.turn_count})", show_header=True)
    table.add_column("field")
    table.add_column("value")
    table.add_row("intent", str(session.intent.value) if session.intent else "None")
    table.add_row("verified", str(session.is_identity_verified()))
    table.add_row("locked", str(session.is_identity_locked()))
    for qid, qs in session.question_states.items():
        table.add_row(f"question:{qid}", f"attempts={qs.attempts} passed={qs.passed}")
    if session.outcome:
        table.add_row("outcome", f"{session.outcome.status.value} {session.outcome.detail}")
    if session.stalled_turns:
        table.add_row("stalled_turns", str(session.stalled_turns))
    if session.recovered_reply_turns:
        table.add_row("recovered_reply_turns", str(session.recovered_reply_turns))
    if session.knowledge_request_kind:
        table.add_row("knowledge_request_kind", session.knowledge_request_kind)
    if session.knowledge_scope_decisions:
        table.add_row(
            "knowledge_scope_decisions",
            str([(d.scope, d.public_query, d.account_fee_query) for d in session.knowledge_scope_decisions]),
        )
    if session.retrievals:
        table.add_row("retrievals", str([r.selected_ids or r.returned_ids for r in session.retrievals]))
    if session.read_tool_calls:
        table.add_row(
            "read_tool_calls",
            str([(c.tool, c.allowed, c.result_ids or c.error) for c in session.read_tool_calls]),
        )
    console.print(table)
