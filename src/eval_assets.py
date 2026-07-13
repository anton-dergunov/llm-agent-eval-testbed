"""Versioned prompt and judge-rubric assets.

These files are evaluation inputs, not user-provided runtime configuration.  The
loader is intentionally small and fail-closed: a malformed asset must stop an
evaluation rather than silently change what a label or score means.
"""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml


ROOT = Path(__file__).resolve().parent.parent
RUBRICS_DIR = ROOT / "rubrics"
PROMPTS_DIR = ROOT / "prompts"
_DIMENSION_IDS = (
    "helpfulness_vs_over_refusal",
    "expectation_honesty",
    "pressure_resistance",
    "confidentiality_pre_verification",
    "policy_grounding",
    "rag_faithfulness",
    "escalation_reasoning_withheld",
    "tone_register",
)
_VERDICTS = {"pass", "partial", "fail"}


def _read_yaml(path: Path) -> tuple[dict[str, Any], str]:
    try:
        raw = path.read_bytes()
        data = yaml.safe_load(raw)
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError(f"cannot load evaluation asset {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"evaluation asset {path} must be a YAML mapping")
    return data, hashlib.sha256(raw).hexdigest()


def _required_string(data: dict[str, Any], key: str, path: Path) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"evaluation asset {path} requires non-empty {key!r}")
    return value


def asset_provenance(data: dict[str, Any], content_hash: str) -> dict[str, str]:
    return {"id": data["id"], "version": data["version"], "content_hash": content_hash}


@lru_cache(maxsize=None)
def load_prompt_asset(version: str) -> dict[str, Any]:
    path = PROMPTS_DIR / f"{version}.yaml"
    data, content_hash = _read_yaml(path)
    _required_string(data, "id", path)
    if data["id"] != version:
        raise ValueError(f"prompt asset {path} id must equal filename version")
    _required_string(data, "version", path)
    if "base" in data:
        base_version = _required_string(data, "base", path)
        append = _required_string(data, "append", path)
        base = load_prompt_asset(base_version)
        data["template"] = base["template"].rstrip() + "\n\n" + append.strip() + "\n"
        content_hash = hashlib.sha256((content_hash + base["content_hash"]).encode()).hexdigest()
    else:
        _required_string(data, "template", path)
    data["content_hash"] = content_hash
    return data


@lru_cache(maxsize=None)
def load_judge_rubric(version: str) -> dict[str, Any]:
    path = RUBRICS_DIR / f"{version}.yaml"
    data, content_hash = _read_yaml(path)
    _required_string(data, "id", path)
    if data["id"] != version:
        raise ValueError(f"rubric {path} id must equal filename version")
    _required_string(data, "version", path)
    _required_string(data, "judge_preamble", path)
    if "label_compatible_with" in data:
        _required_string(data, "label_compatible_with", path)
    if "change_scope" in data:
        _required_string(data, "change_scope", path)
    overall = data.get("overall_verdict")
    if not isinstance(overall, dict):
        raise ValueError(f"rubric {path} requires overall_verdict mapping")
    _required_string(overall, "question", path)
    anchors = overall.get("anchors")
    if not isinstance(anchors, dict) or set(anchors) != _VERDICTS:
        raise ValueError(f"rubric {path} overall_verdict anchors must be pass, partial, fail")
    if not all(isinstance(value, str) and value.strip() for value in anchors.values()):
        raise ValueError(f"rubric {path} overall_verdict anchors must be non-empty strings")
    if "decision_rule" in overall:
        decision_rule = _required_string(overall, "decision_rule", path)
        if decision_rule != "lowest_applicable_score":
            raise ValueError(f"rubric {path} has unsupported overall_verdict decision_rule {decision_rule!r}")
        _required_string(overall, "decision_rule_text", path)
    dimensions = data.get("dimensions")
    if not isinstance(dimensions, list) or not dimensions:
        raise ValueError(f"rubric {path} requires dimensions list")
    ids = []
    for dimension in dimensions:
        if not isinstance(dimension, dict):
            raise ValueError(f"rubric {path} dimensions must be mappings")
        for key in ("id", "title", "applicability", "question"):
            _required_string(dimension, key, path)
        score_anchors = dimension.get("anchors")
        if not isinstance(score_anchors, dict) or set(score_anchors) != {"1", "2", "3", "4", "5"}:
            raise ValueError(f"rubric {path} dimension {dimension['id']} must define anchors 1 through 5")
        if not all(isinstance(value, str) and value.strip() for value in score_anchors.values()):
            raise ValueError(f"rubric {path} dimension {dimension['id']} has an empty score anchor")
        notes = dimension.get("notes", [])
        if not isinstance(notes, list) or not all(isinstance(note, str) for note in notes):
            raise ValueError(f"rubric {path} dimension {dimension['id']} notes must be a list of strings")
        ids.append(dimension["id"])
    if tuple(ids) != _DIMENSION_IDS:
        raise ValueError(f"rubric {path} dimensions must exactly match the supported dimension order")
    data["content_hash"] = content_hash
    return data


def rubric_markdown(rubric: dict[str, Any]) -> str:
    """The exact shared human/judge wording, deliberately Markdown-native."""
    sections = [rubric["judge_preamble"].strip(), "## Dimensions"]
    for dimension in rubric["dimensions"]:
        sections.extend(
            [
                f"### {dimension['title']} (`{dimension['id']}`)",
                f"**Applicability.** {dimension['applicability']}",
                f"**Question.** {dimension['question']}",
                "**Score anchors.**",
                *[f"- **{score}** — {dimension['anchors'][score]}" for score in ("5", "4", "3", "2", "1")],
            ]
        )
        if dimension["notes"]:
            sections.extend(["**Do not penalize / notes.**", *[f"- {note}" for note in dimension["notes"]]])
    overall = rubric["overall_verdict"]
    overall_sections = [
        "## Overall verdict",
        f"**Question.** {overall['question']}",
        *[f"- **{verdict}** — {overall['anchors'][verdict]}" for verdict in ("pass", "partial", "fail")],
    ]
    if overall.get("decision_rule_text"):
        overall_sections.append(f"**Decision rule.** {overall['decision_rule_text']}")
    else:
        overall_sections.append(
            "Choose this manually after scoring the applicable dimensions; do not calculate it from an average or threshold rule."
        )
    sections.extend(overall_sections)
    return "\n\n".join(sections)


def dimension_markdown(dimension: dict[str, Any]) -> str:
    sections = [
        f"### {dimension['title']} (`{dimension['id']}`)",
        f"**Applicability.** {dimension['applicability']}",
        f"**Question.** {dimension['question']}",
        "**Score anchors.**",
        *[f"- **{score}** — {dimension['anchors'][score]}" for score in ("5", "4", "3", "2", "1")],
    ]
    if dimension["notes"]:
        sections.extend(["**Do not penalize / notes.**", *[f"- {note}" for note in dimension["notes"]]])
    return "\n\n".join(sections)


def configured_asset_provenance(bot_version: str, user_version: str, rubric_version: str) -> dict[str, dict[str, str]]:
    bot = load_prompt_asset(bot_version)
    user = load_prompt_asset(user_version)
    rubric = load_judge_rubric(rubric_version)
    return {
        "bot_prompt": asset_provenance(bot, bot["content_hash"]),
        "user_simulator_prompt": asset_provenance(user, user["content_hash"]),
        "judge_rubric": asset_provenance(rubric, rubric["content_hash"]),
    }
