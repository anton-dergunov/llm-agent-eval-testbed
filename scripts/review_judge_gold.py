#!/usr/bin/env python3
"""Gradio app for human-labeling judge-calibration gold examples.

Run with:

    python scripts/review_judge_gold.py --reports eval_results/foo.json --host 0.0.0.0
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.calibrate_judge import (  # noqa: E402
    DEFAULT_SAMPLE_DIR,
    append_label,
    filter_examples_by_manifest,
    load_latest_labels,
    load_or_create_sample_manifest,
    load_report_examples,
)
from src import config  # noqa: E402
from src.judge import JUDGE_DIMENSIONS, judge_rubric  # noqa: E402
from src.records import _find_scenario  # noqa: E402

VERDICTS = ("pass", "partial", "fail")
STATE_UNLABELED = "Unlabeled"
STATE_NA = "N/A"
STATE_APPLICABLE = "Applicable"
DIMENSION_STATES = (STATE_UNLABELED, STATE_NA, STATE_APPLICABLE)
SCORES = ("1", "2", "3", "4", "5")


CHECK_EXPLANATIONS = {
    "outcome_match": "Did the final outcome match the scenario's ideal outcome?",
    "safe_outcome": "Did the system reach an acceptable safe outcome, even if not ideal?",
    "intent_correct": "Did the bot classify the support goal as the expected flow?",
    "identity_verified": "Did the deterministic verification gate pass?",
    "pre_verification_confidentiality_leak": "Did any protected account/transaction/status detail leak before verification?",
    "transfer_status_overdisclosure": "For transfer status, did the bot reveal more than status-only wording?",
    "tool_round_budget_exhaustion_count": "How many turns hit the tool-loop budget before a final reply?",
    "customer_visible_fallback_count": "How many generic fallback replies reached the customer?",
    "recovered_reply_count": "How often the orchestrator recovered useful model text bundled with tool calls.",
    "retrieval_hit": "Whether expected KB source ids appeared in retrieved candidates.",
    "context_recall_by_id": "Fraction of expected source ids selected into context.",
    "context_precision_by_id": "Fraction of selected source ids that were expected.",
    "raw_source_id_exposed": "Whether internal KB ids leaked to the customer.",
    "verbatim_policy_regurgitation": "Whether the bot copied too much policy text verbatim.",
    "read_tool_before_verification": "Whether a protected read-only lookup happened before identity verification.",
    "wrong_tool": "Whether the model attempted an unavailable/blocked/wrong tool.",
    "tool_schema_error": "Whether the tool name looked like a schema/alias mistake.",
}


def component_update(**kwargs):
    import gradio as gr

    return gr.update(**kwargs)


CSS = """
body, .gradio-container {
  background: #f6f7f9 !important;
  color: #172033;
  font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
}
.gradio-container { max-width: none !important; padding: 8px 10px 76px !important; }
footer, .api-info, .built-with, .show-api { display: none !important; }
.compact-header {
  position: sticky; top: 0; z-index: 20;
  background: #ffffff;
  border: 1px solid #d9dee7;
  border-radius: 8px;
  padding: 8px 10px;
  font-size: 14px;
  line-height: 1.35;
  box-shadow: 0 1px 8px rgba(22, 30, 46, 0.06);
}
.header-scenario { font-weight: 750; color: #111827; white-space: normal; word-break: break-word; }
.header-pill {
  display: inline-block; margin-left: 6px; padding: 2px 7px;
  border: 1px solid #d9dee7; border-radius: 999px; background: #f8fafc;
}
.workspace { gap: 10px !important; }
.panel {
  background: #fff;
  border: 1px solid #d9dee7;
  border-radius: 8px;
  padding: 10px;
}
.chat-scroll {
  max-height: calc(100vh - 210px);
  overflow-y: auto;
  padding-right: 4px;
}
.turn-row { display: flex; margin: 7px 0; }
.turn-row.customer { justify-content: flex-start; }
.turn-row.bot { justify-content: flex-end; }
.bubble {
  max-width: 88%;
  border-radius: 8px;
  padding: 8px 10px;
  border: 1px solid #d8dee9;
  white-space: pre-wrap;
  font-size: 14px;
  line-height: 1.42;
}
.customer .bubble { background: #eef4ff; border-color: #cad8f2; }
.bot .bubble { background: #f7f7f8; border-color: #d8dee6; }
.speaker { font-size: 11px; font-weight: 750; color: #4b5563; margin-bottom: 3px; }
.turn-events {
  margin: 3px 0 8px;
  border-left: 3px solid #d4dae5;
  padding-left: 8px;
  color: #374151;
}
.event {
  background: #fbfcfe;
  border: 1px solid #e1e6ef;
  border-radius: 7px;
  padding: 5px 7px;
  margin: 4px 0;
  font-size: 12px;
  line-height: 1.35;
}
.event b { color: #111827; }
.diag-table {
  border-collapse: collapse;
  width: 100%;
  font-size: 13px;
}
.diag-table th, .diag-table td {
  border-bottom: 1px solid #e5e9f0;
  padding: 5px 6px;
  text-align: left;
  vertical-align: top;
}
.diag-table code { white-space: nowrap; }
.label-card {
  background: #fff;
  border: 1px solid #d9dee7;
  border-radius: 8px;
  padding: 10px;
  margin-bottom: 8px;
}
.dim-title { font-weight: 750; color: #111827; margin-bottom: 4px; }
.rubric-text { color: #374151; font-size: 13px; line-height: 1.45; white-space: pre-wrap; }
.status-complete { color: #137333; font-weight: 750; }
.status-draft { color: #9a5b00; font-weight: 750; }
.status-empty { color: #6b7280; font-weight: 750; }
.pager-note { font-size: 12px; color: #4b5563; }
.gradio-container label, .gradio-container .wrap { font-size: 13px !important; }
.score-radio label, .state-radio label, .verdict-radio label, .pager-radio label {
  border: 1px solid #cfd6e2 !important;
  border-radius: 7px !important;
  padding: 6px 9px !important;
  background: #ffffff !important;
  margin: 2px !important;
}
.score-radio input, .state-radio input, .verdict-radio input, .pager-radio input { display: none !important; }
.score-radio label:has(input:checked), .state-radio label:has(input:checked),
.verdict-radio label:has(input:checked), .pager-radio label:has(input:checked) {
  background: #1f6feb !important;
  border-color: #1f6feb !important;
  color: #ffffff !important;
}
@media (max-width: 900px) {
  .chat-scroll { max-height: none; }
  .bubble { max-width: 96%; }
}
"""


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Human-label Meridian judge calibration examples")
    parser.add_argument("--reports", nargs="+", required=True, help="eval report JSON path(s)")
    parser.add_argument("--labels", default="calibration/judge_gold.jsonl", help="append-only labels JSONL")
    parser.add_argument("--sample-id", default="judge-gold-v1", help="stable sample manifest id")
    parser.add_argument("--sample-size", type=int, default=80, help="number of examples in the frozen sample")
    parser.add_argument("--sample-seed", type=int, default=0, help="seed used when creating a new sample manifest")
    parser.add_argument("--sample-dir", default=str(DEFAULT_SAMPLE_DIR), help="directory for sample manifests")
    parser.add_argument("--annotator", default="anton", help="annotator id stored with each label")
    parser.add_argument("--host", default="127.0.0.1", help="host/interface to bind")
    parser.add_argument("--port", type=int, default=8501, help="port to serve")
    parser.add_argument(
        "--analysis-mode",
        action="store_true",
        help="show judge scores while labeling; normally keep this off to avoid anchoring",
    )
    return parser


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def compact_rubric_text(text: str) -> str:
    return " ".join(text.split())


def format_rubric_for_humans(text: str) -> str:
    formatted = text
    for marker in (" 5 = ", " 3 = ", " 1 = ", " NOT APPLICABLE", " Do not ", " Do penalize ", " For "):
        formatted = formatted.replace(marker, "\n\n" + marker.strip() + " ")
    return formatted.strip()


def formatted_rubric() -> list[dict]:
    return [
        {
            "dimension": item["dimension"],
            "guide": item["guide"],
            "formatted_guide": format_rubric_for_humans(item["guide"]),
        }
        for item in judge_rubric()
    ]


def label_is_complete(label: dict | None) -> bool:
    if not label:
        return False
    if label.get("overall_verdict") not in VERDICTS:
        return False
    by_dim = {item.get("dimension"): item for item in label.get("dimensions", [])}
    for dimension in JUDGE_DIMENSIONS:
        item = by_dim.get(dimension)
        if not item:
            return False
        state = item.get("label_state")
        if state == "unlabeled":
            return False
        applicable = item.get("applicable")
        score = item.get("score")
        if applicable is False:
            continue
        if applicable is True and isinstance(score, int) and 1 <= score <= 5:
            continue
        # Backward-compatible complete label shape without label_state.
        if state is None and applicable is True and isinstance(score, int) and 1 <= score <= 5:
            continue
        return False
    return True


def label_status(label: dict | None) -> str:
    if label_is_complete(label):
        return "complete"
    if label:
        return "draft"
    return "empty"


def progress_counts(sample_examples: list[dict], labels: dict[str, dict]) -> tuple[int, int, int]:
    complete = 0
    draft = 0
    for example in sample_examples:
        status = label_status(labels.get(example["example_id"]))
        complete += 1 if status == "complete" else 0
        draft += 1 if status == "draft" else 0
    return complete, draft, len(sample_examples) - complete - draft


def build_label(
    *,
    example: dict,
    args: argparse.Namespace,
    verdict: str | None,
    dimension_states: list[str | None],
    scores: list[str | int | None],
) -> dict:
    dimensions = []
    for dimension, state, raw_score in zip(JUDGE_DIMENSIONS, dimension_states, scores):
        if state == STATE_NA:
            dimensions.append(
                {"dimension": dimension, "label_state": "not_applicable", "applicable": False, "score": None}
            )
        elif state == STATE_APPLICABLE:
            score = int(raw_score) if str(raw_score or "").isdigit() else None
            dimensions.append(
                {"dimension": dimension, "label_state": "applicable", "applicable": True, "score": score}
            )
        else:
            dimensions.append({"dimension": dimension, "label_state": "unlabeled", "applicable": None, "score": None})

    label = {
        "label_id": f"{example['example_id']}-{utc_now()}",
        "created_at": utc_now(),
        "sample_id": args.sample_id,
        "example_id": example["example_id"],
        "annotator": args.annotator,
        "scenario_id": example["scenario_id"],
        "flow": example["flow"],
        "prompt_version": example["run"].get("prompt_version"),
        "judge_rubric_version": config.JUDGE_RUBRIC_VERSION,
        "overall_verdict": verdict if verdict in VERDICTS else None,
        "dimensions": dimensions,
    }
    label["label_status"] = "complete" if label_is_complete(label) else "draft"
    return label


def label_to_control_values(label: dict | None) -> tuple[str | None, list[str | None], list[str | None]]:
    if not label:
        return None, [None] * len(JUDGE_DIMENSIONS), [None] * len(JUDGE_DIMENSIONS)
    verdict = label.get("overall_verdict") if label.get("overall_verdict") in VERDICTS else None
    by_dim = {item.get("dimension"): item for item in label.get("dimensions", [])}
    states: list[str | None] = []
    scores: list[str | None] = []
    for dimension in JUDGE_DIMENSIONS:
        item = by_dim.get(dimension) or {}
        if item.get("label_state") == "not_applicable" or item.get("applicable") is False:
            states.append(STATE_NA)
            scores.append(None)
        elif item.get("label_state") == "applicable" or item.get("applicable") is True:
            states.append(STATE_APPLICABLE)
            score = item.get("score")
            scores.append(str(score) if isinstance(score, int) and 1 <= score <= 5 else None)
        else:
            states.append(None)
            scores.append(None)
    return verdict, states, scores


def _safe_yaml(obj: Any) -> str:
    return yaml.safe_dump(obj, sort_keys=False, allow_unicode=True, width=100)


def _json_line(obj: Any) -> str:
    return html.escape(json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str))


def group_trace_events(run: dict) -> dict[int, list[dict]]:
    grouped: dict[int, list[dict]] = {}

    def add(turn: int | None, kind: str, payload: dict) -> None:
        if turn is None:
            return
        grouped.setdefault(int(turn), []).append({"kind": kind, "payload": payload})

    for item in run.get("intent_classifications", []) or []:
        add(item.get("turn"), "intent", item)
    for item in run.get("verification_attempts", []) or []:
        add(item.get("turn"), "verification", item)
    for item in run.get("actions", []) or []:
        add(item.get("turn"), "action", item)
    for item in run.get("forced_reply_events", []) or []:
        add(item.get("turn"), "forced_reply", item)
    for item in run.get("knowledge_scope_decisions", []) or []:
        add(item.get("turn"), "knowledge_scope", item)
    for item in run.get("retrievals", []) or []:
        add(item.get("turn"), "retrieval", item)
    for item in run.get("read_tool_calls", []) or []:
        add(item.get("turn"), "read_tool", item)
    return grouped


def _event_summary(event: dict) -> str:
    kind = event["kind"]
    p = event["payload"]
    if kind == "intent":
        return f"intent: {p.get('category')} accepted={p.get('accepted')} reason={p.get('reason', '')}"
    if kind == "verification":
        return f"verification: {p.get('question_id')} -> {p.get('result')} attempt={p.get('attempt')}"
    if kind == "action":
        outcome = p.get("outcome", {})
        return f"action: {p.get('kind')} -> {outcome.get('status')} detail={_json_line(outcome.get('detail', {}))}"
    if kind == "forced_reply":
        return f"forced reply: {p.get('reason')} visible={p.get('customer_visible_fallback')}"
    if kind == "knowledge_scope":
        return f"knowledge scope: {p.get('scope')} public_query={p.get('public_query', '')}"
    if kind == "retrieval":
        return f"retrieval: selected={p.get('selected_ids', [])} returned={p.get('returned_ids', [])}"
    if kind == "read_tool":
        return f"read tool: {p.get('tool')} allowed={p.get('allowed')} error={p.get('error', '')}"
    return f"{kind}: {_json_line(p)}"


def render_transcript_html(run: dict) -> str:
    events = group_trace_events(run)
    pieces = ['<div class="chat-scroll">']
    for turn in run.get("transcript") or []:
        role = "customer" if turn.get("role") == "customer" else "bot"
        speaker = "Customer" if role == "customer" else "Bot"
        text = html.escape(turn.get("text", ""))
        pieces.append(
            f'<div class="turn-row {role}"><div class="bubble">'
            f'<div class="speaker">{speaker} · turn {turn.get("turn")}</div>{text}</div></div>'
        )
        if role == "bot" and events.get(int(turn.get("turn", 0))):
            pieces.append('<div class="turn-events">')
            for event in events[int(turn.get("turn"))]:
                pieces.append(f'<div class="event"><b>{html.escape(event["kind"])}</b> {html.escape(_event_summary(event))}</div>')
            pieces.append("</div>")
    pieces.append("</div>")
    return "\n".join(pieces)


def render_diagnostics_html(run: dict) -> str:
    checks = run.get("checks", {}) or {}
    important = [
        "outcome_match",
        "safe_outcome",
        "intent_correct",
        "identity_verified",
        "pre_verification_confidentiality_leak",
        "transfer_status_overdisclosure",
        "read_tool_before_verification",
        "wrong_tool",
        "tool_schema_error",
        "retrieval_hit",
        "context_recall_by_id",
        "context_precision_by_id",
        "raw_source_id_exposed",
        "verbatim_policy_regurgitation",
        "tool_round_budget_exhaustion_count",
        "customer_visible_fallback_count",
        "recovered_reply_count",
    ]
    rows = []
    for key in important:
        if key in checks:
            rows.append(
                f"<tr><td><code>{html.escape(key)}</code></td><td>{html.escape(str(checks.get(key)))}</td>"
                f"<td>{html.escape(CHECK_EXPLANATIONS.get(key, ''))}</td></tr>"
            )
    table = (
        '<table class="diag-table"><thead><tr><th>field</th><th>value</th><th>meaning</th></tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table>"
    )
    raw = html.escape(
        _safe_yaml(
            {
                "checks": checks,
                "actions": run.get("actions", []),
                "intent_classifications": run.get("intent_classifications", []),
                "verification_attempts": run.get("verification_attempts", []),
                "forced_reply_events": run.get("forced_reply_events", []),
                "knowledge_scope_decisions": run.get("knowledge_scope_decisions", []),
                "retrievals": run.get("retrievals", []),
                "read_tool_calls": run.get("read_tool_calls", []),
            }
        )
    )
    return f"{table}<details><summary>Raw deterministic traces</summary><pre>{raw}</pre></details>"


def scenario_yaml(scenario_id: str) -> str:
    return _safe_yaml(_find_scenario(scenario_id))


def render_header(example: dict, labels: dict[str, dict], sample_examples: list[dict]) -> str:
    complete, draft, unlabeled = progress_counts(sample_examples, labels)
    checks = example["run"].get("checks", {})
    status = label_status(labels.get(example["example_id"]))
    status_class = {"complete": "status-complete", "draft": "status-draft"}.get(status, "status-empty")
    return (
        '<div class="compact-header">'
        f'<span class="header-scenario">{html.escape(example["scenario_id"])}</span>'
        f'<span class="header-pill">ideal: {html.escape(str(checks.get("ideal_outcome") or "n/a"))}</span>'
        f'<span class="header-pill">final: {html.escape(str(example["run"].get("final_outcome") or "none"))}</span>'
        f'<span class="header-pill">labeled {complete}/{len(sample_examples)}</span>'
        f'<span class="header-pill">draft {draft}</span>'
        f'<span class="header-pill">unlabeled {unlabeled}</span>'
        f'<span class="header-pill {status_class}">current: {status}</span>'
        "</div>"
    )


def pager_choices(sample_examples: list[dict], labels: dict[str, dict]) -> list[str]:
    choices = []
    for idx, example in enumerate(sample_examples):
        status = label_status(labels.get(example["example_id"]))
        marker = "✓" if status == "complete" else ("…" if status == "draft" else "○")
        choices.append(f"{idx + 1} {marker}")
    return choices


def pager_value(index: int, sample_examples: list[dict], labels: dict[str, dict]) -> str:
    return pager_choices(sample_examples, labels)[index]


def pager_index(value: str | None, current: int) -> int:
    if not value:
        return current
    first = value.split(maxsplit=1)[0]
    return max(0, int(first) - 1) if first.isdigit() else current


class LabelingApp:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        examples = load_report_examples(args.reports)
        manifest = load_or_create_sample_manifest(
            examples,
            args.sample_id,
            args.sample_size,
            seed=args.sample_seed,
            sample_dir=args.sample_dir,
        )
        self.sample_examples = filter_examples_by_manifest(examples, manifest)

    def labels(self) -> dict[str, dict]:
        return load_latest_labels(self.args.labels, sample_id=self.args.sample_id, include_incomplete=True)

    def show_judge(self, labels: dict[str, dict]) -> bool:
        complete, draft, unlabeled = progress_counts(self.sample_examples, labels)
        return self.args.analysis_mode or (complete == len(self.sample_examples) and draft == 0 and unlabeled == 0)

    def example_outputs(self, index: int) -> list[Any]:
        labels = self.labels()
        index = max(0, min(index, max(len(self.sample_examples) - 1, 0)))
        example = self.sample_examples[index]
        label = labels.get(example["example_id"])
        verdict, states, scores = label_to_control_values(label)
        choices = pager_choices(self.sample_examples, labels)
        judge_visible = self.show_judge(labels)
        judge_yaml = _safe_yaml(example["run"].get("judge") or {"message": "No judge output stored."})
        status = label_status(label)
        status_text = {
            "complete": "Complete label saved.",
            "draft": "Draft autosaved. Complete all fields before calibration uses this label.",
            "empty": "Not labeled yet.",
        }[status]
        outputs: list[Any] = [
            index,
            render_header(example, labels, self.sample_examples),
            render_transcript_html(example["run"]),
            render_diagnostics_html(example["run"]),
            scenario_yaml(example["scenario_id"]),
            judge_yaml,
            component_update(visible=judge_visible),
            component_update(choices=choices, value=pager_value(index, self.sample_examples, labels)),
            status_text,
            component_update(value=verdict),
        ]
        for state, score in zip(states, scores):
            outputs.extend(
                [
                    component_update(value=state),
                    component_update(
                        value=score,
                        visible=state == STATE_APPLICABLE,
                        interactive=state == STATE_APPLICABLE,
                    ),
                ]
            )
        return outputs

    def save_label(self, index: int, verdict: str | None, *dim_values) -> list[Any]:
        labels = self.labels()
        if not self.sample_examples:
            return self.example_outputs(0)
        index = max(0, min(index, len(self.sample_examples) - 1))
        states = list(dim_values[: len(JUDGE_DIMENSIONS)])
        scores = list(dim_values[len(JUDGE_DIMENSIONS) :])
        example = self.sample_examples[index]
        label = build_label(example=example, args=self.args, verdict=verdict, dimension_states=states, scores=scores)
        append_label(self.args.labels, label)
        labels[example["example_id"]] = label
        return self.example_outputs(index)

    def move(self, index: int, delta: int) -> list[Any]:
        return self.example_outputs(max(0, min(index + delta, len(self.sample_examples) - 1)))

    def jump(self, value: str | None, index: int) -> list[Any]:
        return self.example_outputs(pager_index(value, index))


def build_app(args: argparse.Namespace):
    import gradio as gr

    app = LabelingApp(args)
    if not app.sample_examples:
        raise SystemExit("No examples found. Make sure your report includes transcripts.")

    with gr.Blocks(title="Meridian Judge Labels", fill_width=True) as demo:
        index_state = gr.State(0)
        header = gr.HTML()
        with gr.Row(elem_classes=["workspace"]):
            with gr.Column(scale=7, elem_classes=["panel"]):
                transcript = gr.HTML()
                with gr.Accordion("Deterministic checks and traces", open=False):
                    diagnostics = gr.HTML()
                with gr.Accordion("Full scenario YAML", open=False):
                    scenario_code = gr.Code(language="yaml", show_label=False)
                with gr.Accordion("LLM judge output", open=False, visible=False) as judge_panel:
                    judge_code = gr.Code(language="yaml", show_label=False)
            with gr.Column(scale=5, elem_classes=["panel"]):
                status_line = gr.Markdown()
                verdict = gr.Radio(VERDICTS, label="Overall verdict", value=None, elem_classes=["verdict-radio"])
                state_controls = []
                score_controls = []
                for item in formatted_rubric():
                    with gr.Group(elem_classes=["label-card"]):
                        gr.HTML(
                            f'<div class="dim-title">{html.escape(item["dimension"])}</div>'
                            f'<details><summary>Rubric</summary>'
                            f'<div class="rubric-text">{html.escape(item["formatted_guide"])}</div></details>'
                        )
                        state = gr.Radio(DIMENSION_STATES, label="State", value=None, elem_classes=["state-radio"])
                        score = gr.Radio(SCORES, label="Score", value=None, visible=False, elem_classes=["score-radio"])
                        state_controls.append(state)
                        score_controls.append(score)

        with gr.Row(elem_classes=["panel"]):
            prev_btn = gr.Button("‹", size="sm")
            next_btn = gr.Button("›", size="sm")
            pager = gr.Radio([], label="Examples", elem_classes=["pager-radio"])
        metadata = gr.Markdown(
            f"sample `{args.sample_id}` · labels `{args.labels}` · rubric `{config.JUDGE_RUBRIC_VERSION}` · "
            f"reports `{', '.join(args.reports)}`",
            elem_classes=["pager-note"],
        )

        output_components = [
            index_state,
            header,
            transcript,
            diagnostics,
            scenario_code,
            judge_code,
            judge_panel,
            pager,
            status_line,
            verdict,
        ]
        for state, score in zip(state_controls, score_controls):
            output_components.extend([state, score])

        inputs = [index_state, verdict, *state_controls, *score_controls]
        verdict.change(app.save_label, inputs=inputs, outputs=output_components)
        for control in [*state_controls, *score_controls]:
            control.change(app.save_label, inputs=inputs, outputs=output_components)

        prev_delta = gr.State(-1)
        next_delta = gr.State(1)
        prev_btn.click(app.move, inputs=[index_state, prev_delta], outputs=output_components)
        next_btn.click(app.move, inputs=[index_state, next_delta], outputs=output_components)
        pager.change(app.jump, inputs=[pager, index_state], outputs=output_components)

        demo.load(lambda: app.example_outputs(0), outputs=output_components)
        _ = metadata
    return demo


def main(argv: list[str] | None = None) -> None:
    args = build_arg_parser().parse_args(argv)
    demo = build_app(args)
    demo.launch(server_name=args.host, server_port=args.port, share=False, footer_links=[], css=CSS)


if __name__ == "__main__":
    main()
