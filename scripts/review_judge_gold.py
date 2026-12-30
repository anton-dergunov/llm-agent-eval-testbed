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
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers.data import YamlLexer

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
from src import kb  # noqa: E402
from src.eval_assets import load_judge_rubric  # noqa: E402
from src.judge import JUDGE_DIMENSIONS, judge_rubric, judge_rubric_provenance  # noqa: E402
from src.records import _find_scenario  # noqa: E402

VERDICTS = ("pass", "partial", "fail")
VERDICT_UNSET = "Unset"
VERDICT_CHOICES = (("Pass", "pass"), ("Partial", "partial"), ("Fail", "fail"))
STATE_UNLABELED = "Unlabeled"
STATE_NA = "N/A"
STATE_APPLICABLE = "Applicable"
SCORES = ("1", "2", "3", "4", "5")
SCORE_CHOICES = SCORES
DIMENSION_CHOICES = (STATE_NA, *SCORES)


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
body { margin: 0 !important; }
.gradio-container { box-sizing: border-box !important; max-width: none !important; padding: 8px 10px 56px !important; }
.gradio-container .main,
.gradio-container .contain {
  box-sizing: border-box !important;
  max-width: none !important;
  padding-left: 10px !important;
  padding-right: 10px !important;
}
footer, .api-info, .built-with, .show-api { display: none !important; }
.workspace { gap: 10px !important; }
.nav-row {
  position: sticky; top: 0; z-index: 20;
  gap: 4px !important;
  margin: 0 0 8px;
  background: #ffffff;
  border: 1px solid #d9dee7;
  border-radius: 8px;
  padding: 7px 8px;
  box-shadow: 0 1px 8px rgba(22, 30, 46, 0.06);
}
.nav-main-row {
  align-items: center !important;
  flex-wrap: nowrap !important;
  gap: 6px !important;
}
.nav-row button {
  min-width: 42px !important;
  max-width: 46px !important;
  padding: 4px 8px !important;
  border-radius: 7px !important;
  font-size: 18px !important;
  font-weight: 400 !important;
  line-height: 1 !important;
}
.jump-dropdown {
  min-width: 0 !important;
  flex: 1 1 auto !important;
}
.jump-dropdown label { display: none !important; }
.progress-label {
  width: max-content !important;
  flex: 0 0 auto !important;
  white-space: nowrap;
  font-size: 13px;
  text-align: right;
}
.progress-label p { margin: 0 !important; }
.nav-status-row {
  color: #374151;
  font-size: 12px;
  line-height: 1.25;
  margin: 0 !important;
  padding: 0 2px;
}
.nav-status-row strong { color: #111827; }
.nav-status-row p { margin: 0 !important; }
.panel {
  background: #fff;
  border: 1px solid #d9dee7;
  border-radius: 8px;
  padding: 10px;
}
.chat-scroll {
  max-height: calc(100vh - 176px);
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
.bot .bubble { background: #f4f1ea; border-color: #ddd6c8; }
.speaker { font-size: 11px; font-weight: 750; color: #4b5563; margin-bottom: 3px; }
.turn-events {
  margin: 3px 0 4px;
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
.event-kind {
  display: inline-block;
  min-width: 82px;
  color: #111827;
  font-weight: 750;
}
.retrieval-context {
  background: #f4f1fb;
  border: 1px solid #d8d0ea;
  border-radius: 8px;
  color: #302b43;
  margin: 5px 0 8px;
  padding: 8px 10px;
}
.retrieval-context summary { cursor: pointer; font-size: 13px; font-weight: 750; }
.retrieval-context pre { margin: 7px 0 0; overflow-x: auto; font-size: 12px; white-space: pre-wrap; }
.retrieval-yaml .nt { color: #5b3b9b; font-weight: 650; }
.retrieval-yaml .p { color: #6b6478; }
.retrieval-yaml .s, .retrieval-yaml .l, .retrieval-yaml .no { color: #1d5b49; }
.retrieval-yaml .c { color: #7b7486; font-style: italic; }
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
.label-panel {
  background: #fff;
  border: 1px solid #d9dee7;
  border-radius: 8px;
  flex: 0 0 auto !important;
  gap: 5px !important;
  min-width: 0 !important;
  padding: 8px 10px;
  width: max-content !important;
}
.dimension-block {
  border-bottom: 1px solid #e6eaf1;
  gap: 2px !important;
  padding: 7px 0;
}
.dimension-block:last-child { border-bottom: 0; }
.dimension-heading p {
  color: #111827;
  font-size: 13px;
  font-weight: 750;
  line-height: 1;
  margin: 2px 0 0 !important;
}
.verdict-heading p {
  margin-top: 0px !important;
}
.dimension-controls {
  display: grid !important;
  grid-template-columns: max-content max-content 1fr !important;
  align-items: center !important;
  gap: 6px !important;
  margin: 0;
  width: 100% !important;
}
/* Dense rubric grid contract: grid-template-columns: minmax(220px, 1fr) max-content max-content max-content; */
.rubric-title-cell { min-width: 220px; }
.guide-spacer button { visibility: hidden; }
.rubric-heading-controls {
  grid-template-columns: max-content max-content 1fr !important;
}
.rubric-heading-controls .rubric-title-cell {
  min-width: 0 !important;
  max-width: none !important;
}
.choice-row {
  align-items: center !important;
  background: transparent !important;
  gap: 0 !important;
  margin: 0 !important;
  min-height: 0 !important;
  padding: 0 0 0 3px !important;
}
.choice-row > div,
.choice-row .form {
  background: #ffffff !important;
  border: 0 !important;
  margin: 0 !important;
  min-height: 0 !important;
  min-width: 0 !important;
  padding: 0 !important;
}
.choice-row .dimension-choice,
.choice-row .verdict-radio {
  display: block !important;
  overflow: visible !important;
  width: max-content !important;
}
.rubric-title-cell {
  min-width: 0 !important;
  max-width: none !important;
}
.dimension-choice {
  width: max-content !important;
}
.dimension-choice {
  min-width: max-content !important;
}
.verdict-controls {
  display: grid !important;
  grid-template-columns: max-content max-content 1fr !important;
  justify-content: start !important;
}
.rubric-title-cell {
  min-width: 0 !important;
}
.rubric-title-cell p {
  white-space: normal !important;
}
.verdict-title-cell {
  min-width: max-content !important;
}
.verdict-controls .verdict-radio {
  grid-column: 3 !important;
}
.rubric-details {
  margin: 0 !important;
  max-width: 100%;
  width: 100%;
}
.rubric-details-control,
.rubric-details-control > div,
.rubric-details-control .form,
.rubric-details-control .prose {
  background: transparent !important;
  border: 0 !important;
  box-shadow: none !important;
  margin: 0 !important;
  min-width: 0 !important;
  padding: 0 !important;
  max-width: 100% !important;
  width: 100% !important;
}
.rubric-summary {
  align-items: center;
  background: #f8f8f8;
  border-radius: 7px;
  color: #111827;
  cursor: pointer;
  display: flex;
  font-size: 13px;
  font-weight: 750;
  gap: 7px;
  justify-content: flex-start;
  line-height: 1;
  list-style: none;
  padding: 11px 10px;
}
.rubric-summary::-webkit-details-marker { display: none; }
.rubric-summary:after {
  content: "i";
  align-items: center;
  background: #ffffff;
  border: 1px solid #111827;
  border-radius: 999px;
  color: #111827;
  display: inline-grid;
  font-size: 10px;
  font-weight: 750;
  height: 16px;
  place-items: center;
  width: 16px;
}
details[open] > .rubric-summary:after {
  content: "×";
  font-size: 12px;
}
.rubric-text {
  color: #374151;
  font-size: 13px;
  line-height: 1.42;
  margin: 5px 0 0;
  max-width: 29ch;
  min-width: 0;
  overflow-wrap: anywhere;
  white-space: normal;
  word-break: normal;
}
.rubric-question {
  font-style: italic;
  margin-bottom: 7px;
}
.rubric-anchor {
  margin: 5px 0;
  font-weight: 400;
}
.rubric-note {
  padding-left: 0;
  margin: 5px 0;
}
.rubric-notes {
  margin: 4px 0 0;
  padding-left: 18px;
}
.rubric-notes li { margin: 4px 0; }
.status-complete { color: #137333; font-weight: 750; }
.status-draft { color: #9a5b00; font-weight: 750; }
.status-empty { color: #6b7280; font-weight: 750; }
.pager-note { font-size: 12px; color: #4b5563; }
.fullscreen-row {
  justify-content: center !important;
  gap: 8px !important;
  margin-top: 8px !important;
}
.fullscreen-row button {
  border-radius: 7px !important;
  font-size: 13px !important;
  min-width: 128px !important;
  padding: 5px 10px !important;
}
.gradio-container label, .gradio-container .wrap { font-size: 13px !important; }
.dimension-choice, .verdict-radio { margin: 0 !important; min-width: 0 !important; }
.dimension-choice fieldset, .verdict-radio fieldset {
  padding: 0 !important;
  margin: 0 !important;
  border: 0 !important;
}
.dimension-choice .wrap, .verdict-radio .wrap {
  gap: 3px !important;
  align-items: center !important;
  flex-wrap: nowrap !important;
}
.dimension-choice label, .verdict-radio label {
  border: 1px solid #cfd6e2 !important;
  border-radius: 7px !important;
  padding: 3px 7px !important;
  background: #ffffff !important;
  margin: 2px !important;
  min-height: 26px !important;
  line-height: 1.2 !important;
}
.dimension-choice label > span, .verdict-radio label > span {
  padding-left: 0 !important;
  margin-left: 0 !important;
}
.dimension-choice input, .verdict-radio input { display: none !important; }
.dimension-choice label:has(input:checked), .verdict-radio label:has(input:checked) {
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
    parser.add_argument("--annotator", default="reviewer", help="annotator id stored with each label")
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
    for marker in (
        " 5 = ",
        " 3 = ",
        " 1 = ",
        " NOT APPLICABLE",
        " If ",
        " In verification, ",
        " Do not ",
        " Do penalize ",
        " For ",
        " Good guidance: ",
        " Bad guidance: ",
    ):
        formatted = formatted.replace(marker, "\n\n" + marker.strip() + " ")
    return formatted.strip()


def rubric_html(text: str | dict) -> str:
    if isinstance(text, dict):
        pieces = ['<div class="rubric-text">']
        pieces.append(f'<div class="rubric-question"><em>{html.escape(text["question"])}</em></div>')
        if text.get("applicability"):
            pieces.append(
                f'<div class="rubric-note"><strong>Applicability</strong>: {html.escape(text["applicability"])}</div>'
            )
        pieces.append('<div class="rubric-note"><strong>Score</strong>:</div>')
        for score in ("5", "4", "3", "2", "1"):
            pieces.append(f'<div class="rubric-anchor">{score} = {html.escape(text["anchors"][score])}</div>')
        if text.get("notes"):
            pieces.append('<div class="rubric-note"><strong>Notes</strong></div>')
            pieces.append('<ul class="rubric-notes">')
            pieces.extend(f"<li>{html.escape(note)}</li>" for note in text["notes"])
            pieces.append("</ul>")
        pieces.append("</div>")
        return "".join(pieces)
    paragraphs = [part.strip() for part in format_rubric_for_humans(text).split("\n\n") if part.strip()]
    pieces = ['<div class="rubric-text">']
    for idx, paragraph in enumerate(paragraphs):
        escaped = html.escape(paragraph)
        if idx == 0:
            pieces.append(f'<div class="rubric-question">{escaped}</div>')
        elif paragraph.startswith(("5 = ", "3 = ", "1 = ", "NOT APPLICABLE")):
            pieces.append(f'<div class="rubric-anchor">{escaped}</div>')
        else:
            pieces.append(f'<div class="rubric-note">{escaped}</div>')
    pieces.append("</div>")
    return "".join(pieces)


def rubric_details_html(item: dict) -> str:
    title = html.escape(item["title"])
    return (
        '<details class="rubric-details">'
        f'<summary class="rubric-summary" aria-label="Show scoring guide for {title}">{title}</summary>'
        f'{item["html"]}</details>'
    )


def overall_verdict_details_html() -> str:
    asset = load_judge_rubric(config.JUDGE_RUBRIC_VERSION)
    overall = asset["overall_verdict"]
    how_to = overall.get(
        "decision_rule_text",
        "Choose this overall judgment manually; it is not calculated from dimension scores.",
    )
    body = (
        '<div class="rubric-text">'
        f'<div class="rubric-question"><em>{html.escape(overall["question"])}</em></div>'
        f'<div class="rubric-note"><strong>How to use it</strong>: {html.escape(how_to)}</div>'
        '<div class="rubric-note"><strong>Verdict</strong>:</div>'
        + "".join(
            f'<div class="rubric-anchor">{verdict} = {html.escape(overall["anchors"][verdict])}</div>'
            for verdict in VERDICTS
        )
        + "</div>"
    )
    return rubric_details_html(
        {"title": "Overall verdict", "html": body}
    )


def formatted_rubric() -> list[dict]:
    return [
        {
            "dimension": item["dimension"],
            "title": item["title"],
            "guide": item["guide"],
            "formatted_guide": format_rubric_for_humans(item["guide"]),
            "html": rubric_html(item),
            "markdown_guide": item["markdown_guide"],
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
    dimension_choices: list[list[str] | str | None] | None = None,
    dimension_states: list[str | None] | None = None,
    scores: list[str | None] | None = None,
) -> dict:
    if dimension_choices is None:
        dimension_choices = [
            STATE_NA if state == STATE_NA else (score if state == STATE_APPLICABLE else None)
            for state, score in zip(dimension_states or [], scores or [])
        ]
    dimensions = []
    for dimension, raw_choice in zip(JUDGE_DIMENSIONS, dimension_choices):
        state, raw_score = dimension_choice_to_state_score(raw_choice)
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
        "judge_rubric_version": getattr(args, "rubric_version", config.JUDGE_RUBRIC_VERSION),
        "judge_rubric": judge_rubric_provenance(),
        "overall_verdict": verdict if verdict in VERDICTS else None,
        "dimensions": dimensions,
    }
    label["label_status"] = "complete" if label_is_complete(label) else "draft"
    return label


def normalize_dimension_choice(selected_items: list[str] | None) -> list[str]:
    return [selected_items[-1]] if selected_items else []


def normalize_verdict_choice(selected_items: list[str] | None) -> list[str]:
    return [selected_items[-1]] if selected_items else []


def verdict_choice_to_value(choice: list[str] | str | None) -> str | None:
    if isinstance(choice, list):
        selected = choice[-1] if choice else None
    else:
        selected = choice
    return selected if selected in VERDICTS else None


def dimension_choice_to_state_score(choice: list[str] | str | None) -> tuple[str, str | None]:
    if isinstance(choice, list):
        selected = choice[-1] if choice else None
    else:
        selected = choice
    if selected == STATE_NA:
        return STATE_NA, None
    if str(selected or "").isdigit():
        return STATE_APPLICABLE, str(selected)
    return STATE_UNLABELED, None


def label_to_control_values(label: dict | None) -> tuple[str, list[str], list[str | None]]:
    if not label:
        return VERDICT_UNSET, [STATE_UNLABELED for _ in JUDGE_DIMENSIONS], [None for _ in JUDGE_DIMENSIONS]
    verdict = label.get("overall_verdict")
    verdict_value = verdict if verdict in VERDICTS else VERDICT_UNSET
    by_dim = {item.get("dimension"): item for item in label.get("dimensions", [])}
    dimension_states: list[str] = []
    scores: list[str | None] = []
    for dimension in JUDGE_DIMENSIONS:
        item = by_dim.get(dimension) or {}
        if item.get("label_state") == "not_applicable" or item.get("applicable") is False:
            dimension_states.append(STATE_NA)
            scores.append(None)
        elif item.get("label_state") == "applicable" or item.get("applicable") is True:
            score = item.get("score")
            dimension_states.append(STATE_APPLICABLE)
            scores.append(str(score) if isinstance(score, int) and 1 <= score <= 5 else None)
        else:
            dimension_states.append(STATE_UNLABELED)
            scores.append(None)
    return verdict_value, dimension_states, scores


class _DisplayYamlDumper(yaml.SafeDumper):
    """Use readable literal blocks for the transcript/context viewer."""


def _display_string(dumper: yaml.Dumper, value: str):
    if "\n" in value:
        # `|-` preserves the content while avoiding a visually misleading empty
        # line and closing quote in the viewer.
        return dumper.represent_scalar("tag:yaml.org,2002:str", value.rstrip("\n"), style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", value)


_DisplayYamlDumper.add_representer(str, _display_string)


def _safe_yaml(obj: Any) -> str:
    """Shared formatter for Full scenario YAML and inline retrieved chunks."""
    return yaml.dump(obj, Dumper=_DisplayYamlDumper, sort_keys=False, allow_unicode=True, width=100)


def _highlight_yaml(obj: Any) -> str:
    """Use YAML syntax highlighting in the HTML transcript and audit panels."""
    return highlight(_safe_yaml(obj), YamlLexer(), HtmlFormatter(nowrap=True))


def _json_line(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str)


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
        return f"{p.get('category')} accepted={p.get('accepted')} reason={p.get('reason', '')}"
    if kind == "verification":
        return f"{p.get('question_id')} -> {p.get('result')} attempt={p.get('attempt')}"
    if kind == "action":
        outcome = p.get("outcome", {})
        detail = outcome.get("detail", {})
        suffix = f" detail={_json_line(detail)}" if detail else ""
        return f"{p.get('kind')} -> {outcome.get('status')}{suffix}"
    if kind == "forced_reply":
        return f"{p.get('reason')} visible={p.get('customer_visible_fallback')}"
    if kind == "knowledge_scope":
        return f"{p.get('scope')} public_query={p.get('public_query', '')}"
    if kind == "retrieval":
        return f"selected={p.get('selected_ids', [])} returned={p.get('returned_ids', [])}"
    if kind == "read_tool":
        return f"{p.get('tool')} allowed={p.get('allowed')} error={p.get('error', '')}"
    return _json_line(p)


def _render_turn_events(events: list[dict]) -> str:
    pieces = ['<div class="turn-events">']
    for event in events:
        kind = html.escape(event["kind"])
        summary = html.escape(_event_summary(event))
        pieces.append(f'<div class="event"><span class="event-kind">{kind}</span>{summary}</div>')
    pieces.append("</div>")
    return "\n".join(pieces)


def _legacy_context(record: dict) -> tuple[list[dict], list[dict]]:
    """Hydrate old ID-only traces only when their KB fingerprint still matches."""
    if record.get("kb_hash") != kb.load_knowledge_base().content_hash:
        return [], []
    search_results = list(record.get("search_results") or [])
    chunks = list(record.get("retrieved_chunks") or [])
    if not search_results and record.get("query"):
        by_id = {item["id"]: item for item in kb.search(record["query"], top_k=5)}
        search_results = [by_id[source_id] for source_id in record.get("returned_ids", []) if source_id in by_id]
    if not chunks and record.get("selected_ids"):
        chunks = kb.retrieve(record["selected_ids"])
    return search_results, chunks


def render_retrieval_context(record: dict) -> str:
    search_results, chunks = _legacy_context(record)
    search_results = record.get("search_results") or search_results
    chunks = record.get("retrieved_chunks") or chunks
    if not chunks:
        if record.get("selected_ids"):
            return '<div class="retrieval-context">Context snapshot unavailable: KB hash does not match this historical run.</div>'
        return ""
    title = f"Retrieved knowledge sent to bot · {len(chunks)} chunk(s)"
    return (
        '<details class="retrieval-context" open>'
        f'<summary>{html.escape(title)}</summary><pre class="retrieval-yaml">{_highlight_yaml(chunks)}</pre></details>'
    )


def render_transcript_html(run: dict) -> str:
    events = group_trace_events(run)
    pieces = ['<div class="chat-scroll">']
    rendered_event_turns = set()
    for turn in run.get("transcript") or []:
        role = "customer" if turn.get("role") == "customer" else "bot"
        speaker = "Customer" if role == "customer" else "Bot"
        text = html.escape(turn.get("text", ""))
        turn_no = int(turn.get("turn", 0) or 0)
        if role == "bot" and events.get(turn_no):
            pieces.append(_render_turn_events(events[turn_no]))
            for event in events[turn_no]:
                if event["kind"] == "retrieval":
                    pieces.append(render_retrieval_context(event["payload"]))
            rendered_event_turns.add(turn_no)
        pieces.append(
            f'<div class="turn-row {role}"><div class="bubble">'
            f'<div class="speaker">{speaker} · turn {turn.get("turn")}</div>{text}</div></div>'
        )
    for turn_no in sorted(set(events) - rendered_event_turns):
        pieces.append(_render_turn_events(events[turn_no]))
    pieces.append("</div>")
    return "\n".join(pieces)


def render_context_audit_html(run: dict) -> str:
    cards = [render_retrieval_context(record) for record in run.get("retrievals", []) or []]
    return "\n".join(card for card in cards if card) or "No knowledge-base context entered the bot context window."


def provenance_text(run: dict, args: argparse.Namespace) -> str:
    historical = run.get("asset_provenance", {}).get("judge_rubric", {})
    active = judge_rubric_provenance()
    bot = run.get("asset_provenance", {}).get("bot_prompt", {})
    return (
        f"**Sample:** `{args.sample_id}` "
        f"**Labels:** `{args.labels}` "
        f"**Reports:** `{', '.join(args.reports)}` "
        f"**Transcript prompt:** `{bot.get('id', run.get('prompt_version', 'unknown'))}` "
        f"`{bot.get('content_hash', 'hash unavailable')}` "
        f"**Historical judge rubric:** `{historical.get('id', run.get('judge_rubric_version', 'unknown'))}` "
        f"`{historical.get('content_hash', 'hash unavailable')}` "
        f"**Human labeling rubric:** `{active['id']}` `{active['content_hash']}`"
    )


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


def progress_text(sample_examples: list[dict], labels: dict[str, dict]) -> str:
    complete, _, _ = progress_counts(sample_examples, labels)
    return f"Labeled: {complete}/{len(sample_examples)}"


def nav_status_text(index: int, sample_examples: list[dict], labels: dict[str, dict]) -> str:
    index = max(0, min(index, max(len(sample_examples) - 1, 0)))
    example = sample_examples[index]
    run = example.get("run", {})
    checks = run.get("checks", {})
    ideal = checks.get("ideal_outcome") or "n/a"
    final = run.get("final_outcome") or "none"
    return f"**Ideal:** {ideal}&nbsp;&nbsp;&nbsp;&nbsp; **Final:** {final}&nbsp;&nbsp;&nbsp;&nbsp; {progress_text(sample_examples, labels)}"


def example_choices(sample_examples: list[dict], labels: dict[str, dict]) -> list[tuple[str, str]]:
    choices = []
    for idx, example in enumerate(sample_examples):
        status = label_status(labels.get(example["example_id"]))
        marker = "✓" if status == "complete" else "★"
        run = example.get("run", {})
        # The short opaque suffix distinguishes repeated trajectories of the
        # same scenario without making the jump control unnecessarily wide.
        short_id = example["example_id"].rsplit("-", maxsplit=1)[-1][:8]
        label = f"{marker} {idx + 1}/{len(sample_examples)} · {example['scenario_id']} · {short_id}"
        choices.append((label, example["example_id"]))
    return choices


def example_value(index: int, sample_examples: list[dict], labels: dict[str, dict]) -> str:
    return sample_examples[index]["example_id"]


def example_index(value: str | None, current: int, sample_examples: list[dict] | None = None) -> int:
    if not value:
        return current
    if sample_examples:
        for idx, example in enumerate(sample_examples):
            if value == example["example_id"]:
                return idx
    # Defensive fallback for labels emitted by older versions of the UI.
    without_marker = value[2:] if len(value) > 2 and value[1] == " " else value
    first = without_marker.split("/", maxsplit=1)[0]
    return max(0, int(first) - 1) if first.isdigit() else current


def toggle_guide(is_open: bool) -> tuple[bool, Any]:
    next_open = not bool(is_open)
    return next_open, component_update(visible=next_open)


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
        target = manifest.get("labeling_rubric")
        if target and target != judge_rubric_provenance():
            raise SystemExit(
                "sample manifest targets a different labeling rubric; use a matching frozen rubric before labeling"
            )
        self.sample_examples = filter_examples_by_manifest(examples, manifest)

    def labels(self) -> dict[str, dict]:
        return load_latest_labels(self.args.labels, sample_id=self.args.sample_id, include_incomplete=True)

    def _score_updates(self, states: list[str], scores: list[str | None]) -> list[dict]:
        return [
            component_update(visible=True, interactive=state == STATE_APPLICABLE, value=score)
            for state, score in zip(states, scores)
        ]

    def show_judge(self, labels: dict[str, dict]) -> bool:
        complete, draft, unlabeled = progress_counts(self.sample_examples, labels)
        return self.args.analysis_mode or (complete == len(self.sample_examples) and draft == 0 and unlabeled == 0)

    def autosave_outputs(
        self, index: int, labels: dict[str, dict], dimension_choices: list[list[str]]
    ) -> list[Any]:
        index = max(0, min(index, max(len(self.sample_examples) - 1, 0)))
        choices = example_choices(self.sample_examples, labels)
        return [
            component_update(choices=choices, value=example_value(index, self.sample_examples, labels)),
            progress_text(self.sample_examples, labels),
            nav_status_text(index, self.sample_examples, labels),
            component_update(visible=self.show_judge(labels)),
            *[component_update(value=choice) for choice in dimension_choices],
        ]

    def example_outputs(self, index: int) -> list[Any]:
        labels = self.labels()
        index = max(0, min(index, max(len(self.sample_examples) - 1, 0)))
        example = self.sample_examples[index]
        label = labels.get(example["example_id"])
        verdict_value, dimension_states, dimension_scores = label_to_control_values(label)
        verdict = [verdict_value] if verdict_value in VERDICTS else []
        dimension_choices = [
            [STATE_NA] if state == STATE_NA else ([score] if state == STATE_APPLICABLE and score else [])
            for state, score in zip(dimension_states, dimension_scores)
        ]
        choices = example_choices(self.sample_examples, labels)
        judge_visible = self.show_judge(labels)
        judge_yaml = _safe_yaml(example["run"].get("judge") or {"message": "No judge output stored."})
        outputs: list[Any] = [
            index,
            component_update(choices=choices, value=example_value(index, self.sample_examples, labels)),
            progress_text(self.sample_examples, labels),
            nav_status_text(index, self.sample_examples, labels),
            render_transcript_html(example["run"]),
            component_update(value=verdict),
        ]
        for choice in dimension_choices:
            outputs.append(component_update(value=choice))
        outputs.extend(
            [
                render_diagnostics_html(example["run"]),
                scenario_yaml(example["scenario_id"]),
                judge_yaml,
                component_update(visible=judge_visible),
                render_context_audit_html(example["run"]),
                provenance_text(example["run"], self.args),
            ]
        )
        return outputs

    def save_label(self, index: int, verdict: list[str] | str | None, *dim_values) -> list[Any]:
        labels = self.labels()
        if not self.sample_examples:
            return []
        index = max(0, min(index, len(self.sample_examples) - 1))
        verdict_value = verdict_choice_to_value(verdict)
        dimension_choices = [normalize_dimension_choice(value) for value in dim_values[: len(JUDGE_DIMENSIONS)]]
        example = self.sample_examples[index]
        label = build_label(example=example, args=self.args, verdict=verdict_value, dimension_choices=dimension_choices)
        append_label(self.args.labels, label)
        labels[example["example_id"]] = label
        _, states, scores = label_to_control_values(label)
        normalized_choices = [
            [STATE_NA] if state == STATE_NA else ([score] if state == STATE_APPLICABLE and score else [])
            for state, score in zip(states, scores)
        ]
        return self.autosave_outputs(index, labels, normalized_choices)

    def move(self, index: int, delta: int) -> list[Any]:
        return self.example_outputs(max(0, min(index + delta, len(self.sample_examples) - 1)))

    def jump(self, value: str | None, index: int) -> list[Any]:
        return self.example_outputs(example_index(value, index, self.sample_examples))


def build_app(args: argparse.Namespace):
    import gradio as gr

    app = LabelingApp(args)
    if not app.sample_examples:
        raise SystemExit("No examples found. Make sure your report includes transcripts.")

    with gr.Blocks(title="Meridian Judge Labels", fill_width=True) as demo:
        index_state = gr.State(0)
        with gr.Column(elem_classes=["nav-row"]):
            with gr.Row(elem_classes=["nav-main-row"]):
                jump = gr.Dropdown(
                    [],
                    label="Jump",
                    show_label=False,
                    filterable=True,
                    container=False,
                    elem_classes=["jump-dropdown"],
                    scale=1,
                    min_width=0,
                )
                prev_btn = gr.Button("←", size="sm", min_width=42, scale=0)
                next_btn = gr.Button("→", size="sm", min_width=42, scale=0)
            progress = gr.Markdown(
                elem_classes=["progress-label"],
                visible=False,
                scale=0,
                container=False,
                padding=False,
            )
            status = gr.Markdown(
                elem_classes=["nav-status-row"],
                container=False,
                padding=False,
            )
        with gr.Row(elem_classes=["workspace"]):
            with gr.Column(scale=1, elem_classes=["panel"]):
                transcript = gr.HTML()
            with gr.Column(scale=0, min_width=0, elem_classes=["label-panel"]):
                with gr.Column(elem_classes=["dimension-block"]):
                    gr.HTML(
                        overall_verdict_details_html(),
                        container=False,
                        padding=False,
                        elem_classes=["rubric-details-control"],
                    )
                    with gr.Row(
                        elem_classes=["choice-row"],
                        equal_height=False,
                        variant="compact",
                    ):
                        verdict = gr.CheckboxGroup(
                            VERDICT_CHOICES,
                            label="Overall verdict",
                            value=[],
                            show_label=False,
                            container=False,
                            elem_classes=["verdict-radio"],
                            scale=1,
                            min_width=0,
                        )
                dimension_controls = []
                for item in formatted_rubric():
                    with gr.Column(elem_classes=["dimension-block"]):
                        gr.HTML(
                            rubric_details_html(item),
                            container=False,
                            padding=False,
                            elem_classes=["rubric-details-control"],
                        )
                        with gr.Row(elem_classes=["choice-row"], equal_height=False, variant="compact"):
                            dimension_choice = gr.CheckboxGroup(
                                DIMENSION_CHOICES,
                                label="Score",
                                value=[],
                                show_label=False,
                                container=False,
                                elem_classes=["dimension-choice"],
                                scale=1,
                                min_width=0,
                            )
                        dimension_controls.append(dimension_choice)

        with gr.Accordion("Deterministic checks and traces", open=False):
            diagnostics = gr.HTML()
        with gr.Accordion("Knowledge context audit trail", open=False):
            context_audit = gr.HTML()
        with gr.Accordion("Full scenario YAML", open=False):
            scenario_code = gr.Code(language="yaml", show_label=False)
        with gr.Accordion("LLM judge output", open=False, visible=False) as judge_panel:
            judge_code = gr.Code(language="yaml", show_label=False)

        metadata = gr.Markdown(
            provenance_text({}, args),
            elem_classes=["pager-note"],
        )
        with gr.Row(elem_classes=["fullscreen-row"]):
            fullscreen_btn = gr.Button("Fullscreen", size="sm", scale=0)
            exit_fullscreen_btn = gr.Button("Exit fullscreen", size="sm", scale=0)

        full_output_components = [
            index_state,
            jump,
            progress,
            status,
            transcript,
            verdict,
        ]
        full_output_components.extend(dimension_controls)
        full_output_components.extend([diagnostics, scenario_code, judge_code, judge_panel, context_audit, metadata])

        autosave_output_components = [jump, progress, status, judge_panel, *dimension_controls]

        inputs = [index_state, verdict, *dimension_controls]
        verdict.change(
            normalize_verdict_choice,
            inputs=verdict,
            outputs=verdict,
            show_progress="hidden",
            trigger_mode="always_last",
        ).then(
            app.save_label,
            inputs=inputs,
            outputs=autosave_output_components,
            show_progress="hidden",
            trigger_mode="always_last",
        )
        for control in dimension_controls:
            control.change(
                normalize_dimension_choice,
                inputs=control,
                outputs=control,
                show_progress="hidden",
                trigger_mode="always_last",
            ).then(
                app.save_label,
                inputs=inputs,
                outputs=autosave_output_components,
                show_progress="hidden",
                trigger_mode="always_last",
            )

        prev_delta = gr.State(-1)
        next_delta = gr.State(1)
        prev_btn.click(app.move, inputs=[index_state, prev_delta], outputs=full_output_components, show_progress="hidden")
        next_btn.click(app.move, inputs=[index_state, next_delta], outputs=full_output_components, show_progress="hidden")
        jump.change(app.jump, inputs=[jump, index_state], outputs=full_output_components, show_progress="hidden")
        fullscreen_btn.click(
            fn=None,
            inputs=None,
            outputs=None,
            show_progress="hidden",
            js="""() => {
                const root = document.documentElement;
                const request = root.requestFullscreen || root.webkitRequestFullscreen || root.msRequestFullscreen;
                if (request) {
                    request.call(root);
                }
                return [];
            }""",
        )
        exit_fullscreen_btn.click(
            fn=None,
            inputs=None,
            outputs=None,
            show_progress="hidden",
            js="""() => {
                const exit = document.exitFullscreen || document.webkitExitFullscreen || document.msExitFullscreen;
                if (exit) {
                    exit.call(document);
                }
                return [];
            }""",
        )

        demo.load(lambda: app.example_outputs(0), outputs=full_output_components)
        _ = metadata
    return demo


def main(argv: list[str] | None = None) -> None:
    args = build_arg_parser().parse_args(argv)
    demo = build_app(args)
    demo.launch(server_name=args.host, server_port=args.port, share=False, footer_links=[], css=CSS)


if __name__ == "__main__":
    main()
