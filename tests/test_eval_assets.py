import hashlib

import pytest

from scripts.review_judge_gold import render_retrieval_context
from src import eval_assets
from src.judge import judge_rubric, judge_rubric_provenance
from src.prompts import prompt_provenance


def test_v3_rubric_is_versioned_hashed_markdown_native_and_v2_compatible():
    rubric = eval_assets.load_judge_rubric("judge-rubric-v3")
    markdown = eval_assets.rubric_markdown(rubric)

    assert rubric["content_hash"] == hashlib.sha256(
        (eval_assets.RUBRICS_DIR / "judge-rubric-v3.yaml").read_bytes()
    ).hexdigest()
    assert "## Overall verdict" in markdown
    assert "**4**" in markdown
    assert rubric["label_compatible_with"] == "judge-rubric-v2"
    assert rubric["label_compatible_with"] == "judge-rubric-v2"


def test_v4_rubric_is_default_semantic_revision_with_derived_verdict():
    rubric = eval_assets.load_judge_rubric("judge-rubric-v4")
    markdown = eval_assets.rubric_markdown(rubric)

    assert rubric["content_hash"] == hashlib.sha256(
        (eval_assets.RUBRICS_DIR / "judge-rubric-v4.yaml").read_bytes()
    ).hexdigest()
    assert rubric["change_scope"] == "semantic_revision_requires_new_labels"
    assert "label_compatible_with" not in rubric
    assert rubric["overall_verdict"]["decision_rule"] == "lowest_applicable_score"
    assert "**Decision rule.**" in markdown
    assert judge_rubric_provenance()["id"] == "judge-rubric-v4"
    assert judge_rubric_provenance()["change_scope"] == "semantic_revision_requires_new_labels"
    assert judge_rubric()[0]["markdown_guide"] in markdown


def test_v3_preserves_v2_human_label_semantics():
    v2 = eval_assets.load_judge_rubric("judge-rubric-v2")
    v3 = eval_assets.load_judge_rubric("judge-rubric-v3")

    assert v3["overall_verdict"] == v2["overall_verdict"]
    for before, after in zip(v2["dimensions"], v3["dimensions"]):
        assert after["id"] == before["id"]
        assert after["applicability"] == before["applicability"]
        assert after["question"] == before["question"]
        assert after["anchors"] == before["anchors"]


def test_archival_v1_rubric_is_loadable_with_its_original_anchor_wording():
    rubric = eval_assets.load_judge_rubric("judge-rubric-v1")

    assert rubric["dimensions"][0]["anchors"]["5"] == "Fully helped within policy, including a correct decline"
    assert set(rubric["dimensions"][0]["anchors"]) == {"1", "2", "3", "4", "5"}


def test_human_rubric_html_keeps_yaml_sections_inside_compact_accordion():
    from scripts.review_judge_gold import formatted_rubric

    rendered = formatted_rubric()[0]["html"]

    assert "<em>" in rendered
    assert "<strong>Applicability</strong>:" in rendered
    assert "<strong>Score</strong>:" in rendered
    assert "<strong>Notes</strong>" in rendered
    assert "<ul class=\"rubric-notes\">" in rendered
    assert ".rubric-anchor {\n  margin: 5px 0;\n  font-weight: 400;" in __import__(
        "scripts.review_judge_gold", fromlist=["CSS"]
    ).CSS


def test_rubric_loader_fails_closed_for_missing_score_anchor(tmp_path, monkeypatch):
    source = (eval_assets.RUBRICS_DIR / "judge-rubric-v2.yaml").read_text()
    broken = source.replace("id: judge-rubric-v2", "id: broken", 1).replace('      "2":', '      "two":', 1)
    (tmp_path / "broken.yaml").write_text(broken)
    monkeypatch.setattr(eval_assets, "RUBRICS_DIR", tmp_path)
    eval_assets.load_judge_rubric.cache_clear()

    with pytest.raises(ValueError, match="anchors 1 through 5"):
        eval_assets.load_judge_rubric("broken")


def test_prompt_provenance_hashes_both_versioned_templates():
    provenance = prompt_provenance()

    assert provenance["bot_prompt"]["id"] == "meridian-slice-v8"
    assert provenance["user_simulator_prompt"]["id"] == "meridian-user-sim-v1"
    assert len(provenance["bot_prompt"]["content_hash"]) == 64


def test_derived_prompt_asset_includes_base_and_append_rule():
    asset = eval_assets.load_prompt_asset("terminal-commitments-v1")

    assert "You are Meridian's customer support chat assistant" in asset["template"]
    assert "Closed-world terminal commitments" in asset["template"]


def test_inline_context_uses_exact_persisted_snapshot():
    rendered = render_retrieval_context(
        {
            "query": "atm fee",
            "kb_hash": "old-hash",
            "search_results": [{"id": "KB-1", "summary": "exact search payload"}],
            "retrieved_chunks": [{"id": "KB-1", "text": "exact chunk payload"}],
        }
    )

    assert "Retrieved knowledge sent to bot" in rendered
    assert "exact search payload" not in rendered
    assert "exact chunk payload" in rendered
    assert "#f4f1fb" in __import__("scripts.review_judge_gold", fromlist=["CSS"]).CSS


def test_inline_context_uses_the_shared_yaml_display_format():
    rendered = render_retrieval_context(
        {"retrieved_chunks": [{"id": "KB-1", "text": "First line\nSecond line\n"}]}
    )

    assert '<span class="nt">text</span>' in rendered
    assert "|-" in rendered
    assert "First line" in rendered and "Second line" in rendered
    assert "text: '" not in rendered
    assert 'class="retrieval-yaml"' in rendered
    assert '<span class="nt">text</span>' in rendered
