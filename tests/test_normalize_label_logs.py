import json

from scripts.normalize_label_logs import compact


def _row(example_id, status, note):
    return json.dumps({"example_id": example_id, "label_status": status, "note": note})


def test_compaction_keeps_the_last_finished_label_not_a_later_draft(tmp_path):
    path = tmp_path / "labels.jsonl"
    rows = [
        _row("a", "complete", "first"),
        _row("a", "complete", "final"),
        _row("a", "draft", "reopened by accident"),
        _row("b", "draft", "first"),
        _row("b", "draft", "last"),
    ]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    kept, _, _ = compact(path)

    assert [json.loads(line)["note"] for line in kept] == ["final", "last"]
