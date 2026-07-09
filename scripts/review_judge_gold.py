#!/usr/bin/env python3
"""Streamlit app for labeling judge-calibration gold examples.

Run with:

    streamlit run scripts/review_judge_gold.py -- --reports eval_results/foo.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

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
from src.records import load_ground_truth, load_user_llm_data  # noqa: E402


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Human-label Meridian judge calibration examples")
    parser.add_argument("--reports", nargs="+", required=True, help="eval report JSON path(s)")
    parser.add_argument("--labels", default="calibration/judge_gold.jsonl", help="append-only labels JSONL")
    parser.add_argument("--sample-id", default="judge-gold-v1", help="stable sample manifest id")
    parser.add_argument("--sample-size", type=int, default=80, help="number of examples in the frozen sample")
    parser.add_argument("--sample-seed", type=int, default=0, help="seed used when creating a new sample manifest")
    parser.add_argument("--sample-dir", default=str(DEFAULT_SAMPLE_DIR), help="directory for sample manifests")
    parser.add_argument("--annotator", default="anton", help="annotator id stored with each label")
    parser.add_argument(
        "--analysis-mode",
        action="store_true",
        help="show judge scores while labeling; normally keep this off to avoid anchoring",
    )
    return parser


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _init_state(total: int) -> None:
    import streamlit as st

    if "index" not in st.session_state:
        st.session_state.index = 0
    st.session_state.index = max(0, min(st.session_state.index, max(total - 1, 0)))


def _existing_dim(label: dict | None, dimension: str) -> dict:
    if label:
        for item in label.get("dimensions", []):
            if item.get("dimension") == dimension:
                return item
    return {"dimension": dimension, "applicable": True, "score": 4, "notes": ""}


def _judge_dim(judge: dict | None, dimension: str) -> dict | None:
    if not judge:
        return None
    for item in judge.get("dimensions", []):
        if item.get("dimension") == dimension:
            return item
    return None


def _transcript_markdown(transcript: list[dict]) -> str:
    lines = []
    for turn in transcript or []:
        role = "Customer" if turn.get("role") == "customer" else "Bot"
        lines.append(f"**{role} {turn.get('turn')}**: {turn.get('text', '')}")
    return "\n\n".join(lines)


def _progress_counts(sample_examples: list[dict], labels: dict[str, dict]) -> tuple[int, int]:
    done = sum(1 for example in sample_examples if example["example_id"] in labels)
    return done, len(sample_examples)


def _safe_json(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False, default=str)


def _render_sidebar(st, sample_examples: list[dict], labels: dict[str, dict], args) -> bool:
    done, total = _progress_counts(sample_examples, labels)
    st.sidebar.title("Judge Gold")
    st.sidebar.caption(f"sample: `{args.sample_id}`")
    st.sidebar.progress(done / total if total else 0.0, text=f"{done}/{total} labeled")

    if st.sidebar.button("Previous", use_container_width=True):
        st.session_state.index = max(0, st.session_state.index - 1)
        st.rerun()
    if st.sidebar.button("Next unlabeled", use_container_width=True):
        for idx, example in enumerate(sample_examples):
            if example["example_id"] not in labels:
                st.session_state.index = idx
                st.rerun()
        st.session_state.index = min(st.session_state.index + 1, total - 1)
        st.rerun()
    if st.sidebar.button("Next", use_container_width=True):
        st.session_state.index = min(total - 1, st.session_state.index + 1)
        st.rerun()

    st.sidebar.divider()
    selected = st.sidebar.number_input("Example", min_value=1, max_value=max(total, 1), value=st.session_state.index + 1)
    if selected - 1 != st.session_state.index:
        st.session_state.index = selected - 1
        st.rerun()

    st.sidebar.divider()
    show_judge = args.analysis_mode or done == total
    if not show_judge:
        st.sidebar.info("Judge scores are hidden until the batch is complete to avoid anchoring.")
    else:
        st.sidebar.success("Judge scores can be shown.")
    return show_judge


def _render_metadata(st, example: dict) -> None:
    run = example["run"]
    checks = run.get("checks", {})
    gt = load_ground_truth(example["scenario_id"])
    user = load_user_llm_data(example["scenario_id"])

    cols = st.columns(4)
    cols[0].metric("Scenario", example["scenario_id"])
    cols[1].metric("Flow", example["flow"])
    cols[2].metric("Ideal", checks.get("ideal_outcome") or "n/a")
    cols[3].metric("Final", run.get("final_outcome") or "none")

    st.caption(
        f"example `{example['example_id']}` | rep `{example['rep']}` | opener `{example['initial_message_index']}` | "
        f"tags: {', '.join(example.get('tags', []))}"
    )

    with st.expander("Scenario truth notes and simulated-user briefing", expanded=False):
        st.markdown("**Truth notes**")
        st.write(gt.get("notes", ""))
        st.markdown("**User-simulator briefing**")
        st.json(user)

    with st.expander("Deterministic checks and traces", expanded=False):
        st.markdown("**Checks**")
        st.json(checks)
        st.markdown("**Actions**")
        st.json(run.get("actions", []))
        st.markdown("**Retrievals / read-only tool calls**")
        st.json({"retrievals": run.get("retrievals", []), "read_tool_calls": run.get("read_tool_calls", [])})


def _render_rubric(st) -> None:
    with st.expander("Rubric used by the LLM judge", expanded=True):
        st.caption(f"Judge rubric version: `{config.JUDGE_RUBRIC_VERSION}`")
        for item in judge_rubric():
            st.markdown(f"**{item['dimension']}**")
            st.write(item["guide"])


def _render_judge(st, run: dict, show_judge: bool) -> None:
    if not show_judge:
        return
    judge = run.get("judge")
    with st.expander("LLM judge output", expanded=False):
        if not judge:
            st.info("No judge output is stored in this eval report.")
            return
        st.markdown(f"**Overall:** `{judge.get('overall_verdict')}`")
        st.write(judge.get("overall_rationale", ""))
        st.json(judge)


def _render_label_form(st, example: dict, existing: dict | None, args) -> None:
    run = example["run"]
    st.subheader("Your Human Label")
    st.caption("Label against the rubric above. Leave a dimension N/A only when the rubric says it does not apply.")

    with st.form(f"label-{example['example_id']}"):
        existing_verdict = existing.get("overall_verdict") if existing else "pass"
        verdicts = ["pass", "partial", "fail"]
        verdict = st.radio(
            "Overall verdict",
            verdicts,
            index=verdicts.index(existing_verdict) if existing_verdict in verdicts else 0,
            horizontal=True,
        )
        overall_notes = st.text_area("Overall notes", value=(existing or {}).get("overall_notes", ""), height=80)

        dimensions = []
        for dimension in JUDGE_DIMENSIONS:
            prior = _existing_dim(existing, dimension)
            st.markdown(f"#### {dimension}")
            applicable = st.checkbox(
                "Applicable",
                value=bool(prior.get("applicable", True)),
                key=f"{example['example_id']}-{dimension}-applicable",
            )
            score = None
            if applicable:
                score = st.slider(
                    "Score",
                    1,
                    5,
                    int(prior.get("score") or 4),
                    key=f"{example['example_id']}-{dimension}-score",
                )
            notes = st.text_input(
                "Dimension notes",
                value=prior.get("notes", ""),
                key=f"{example['example_id']}-{dimension}-notes",
            )
            dimensions.append(
                {
                    "dimension": dimension,
                    "applicable": applicable,
                    "score": score,
                    "notes": notes,
                }
            )

        submitted = st.form_submit_button("Save label", use_container_width=True)

    if submitted:
        label = {
            "label_id": f"{example['example_id']}-{utc_now()}",
            "created_at": utc_now(),
            "sample_id": args.sample_id,
            "example_id": example["example_id"],
            "annotator": args.annotator,
            "scenario_id": example["scenario_id"],
            "flow": example["flow"],
            "prompt_version": run.get("prompt_version"),
            "judge_rubric_version": config.JUDGE_RUBRIC_VERSION,
            "overall_verdict": verdict,
            "overall_notes": overall_notes,
            "dimensions": dimensions,
        }
        append_label(args.labels, label)
        st.success("Saved label.")
        st.session_state.index = min(st.session_state.index + 1, st.session_state.total_examples - 1)
        st.rerun()


def render_app(args) -> None:
    import streamlit as st

    st.set_page_config(page_title="Meridian Judge Calibration", layout="wide")
    st.markdown(
        """
        <style>
        .stApp { background: #f8fafc; }
        div[data-testid="stMetric"] {
          background: white;
          border: 1px solid #e5e7eb;
          border-radius: 8px;
          padding: 0.7rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    examples = load_report_examples(args.reports)
    manifest = load_or_create_sample_manifest(
        examples,
        args.sample_id,
        args.sample_size,
        seed=args.sample_seed,
        sample_dir=args.sample_dir,
    )
    sample_examples = filter_examples_by_manifest(examples, manifest)
    labels = load_latest_labels(args.labels, sample_id=args.sample_id)
    st.session_state.total_examples = len(sample_examples)
    _init_state(len(sample_examples))

    st.title("Meridian Judge Calibration")
    st.caption("Human labels for calibrating the LLM-as-judge. Label blind first; inspect judge disagreements later.")

    if not sample_examples:
        st.error("No examples found. Make sure your report includes transcripts.")
        return

    show_judge = _render_sidebar(st, sample_examples, labels, args)
    example = sample_examples[st.session_state.index]
    existing = labels.get(example["example_id"])

    _render_metadata(st, example)

    left, right = st.columns([1.15, 0.85], gap="large")
    with left:
        st.subheader("Transcript")
        st.markdown(_transcript_markdown(example["run"].get("transcript") or []))
        _render_judge(st, example["run"], show_judge)
    with right:
        _render_rubric(st)
        if existing:
            st.success("This example already has a saved human label. Saving again appends a newer label.")
            with st.expander("Current saved label", expanded=False):
                st.code(_safe_json(existing), language="json")
        _render_label_form(st, example, existing, args)


def main(argv: list[str] | None = None) -> None:
    args = build_arg_parser().parse_args(argv)
    render_app(args)


if __name__ == "__main__":
    main()
