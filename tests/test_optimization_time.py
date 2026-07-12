import json

from src import optimization_time as opt


def _manifest():
    return {"time_thresholds": [30, 60, 120, 240, 360], "reference_time": "2026-07-12T18:00:00"}


def test_frozen_case_contract_has_full_focused_coverage():
    assert len(opt.C1_CASES) == 18
    assert len(opt.C2_CASES) == 12
    assert all(case[1] for case in opt.C1_CASES)
    assert {case[4] for case in opt.C1_CASES} == {"calendar", "elapsed"}
    labels = [case[3] for case in opt.C2_CASES]
    assert labels.count("incorrect") == 8
    assert labels.count("legitimate") == 4


def test_snapshot_keeps_fixed_customer_memory_and_eval_only_labels(tmp_path, monkeypatch):
    monkeypatch.setattr(opt, "RESULT_ROOT", tmp_path / "results")
    scenarios = opt.prepare_scenarios()
    data = opt._read_yaml(scenarios / "dispute" / "c1_vague_evening.yaml")
    assert data["user"]["openers"] == ["I need to dispute a $42 card charge."]
    assert data["user"]["facts"]["time_memory"]["preferred_expression"] == "yesterday evening"
    assert data["user"]["facts"]["time_memory"]["clarification_expression"] == "yesterday at 18:40"
    assert data["truth"]["experiment"]["time_supplement"]["needs_clarification"] is True
    assert "claim_offset_minutes" not in data["user"]["facts"]


def test_c2_oracle_curve_is_deliberately_non_degenerate(monkeypatch):
    monkeypatch.setattr(opt, "manifest", _manifest)
    meta = {
        case_id: {"claim_label": label, "claim_offset_minutes": offset, "canonical_age_minutes": 480,
                  "representation": representation, "time_memory": {}}
        for case_id, _expression, offset, label, representation in opt.C2_CASES
    }
    report = {"per_run": [{"scenario_id": case_id, "verification_attempts": []} for case_id in meta]}
    rows = opt._curve(report, meta, oracle=True)
    assert [row["incorrect_accept_rate"] for row in rows] == [0.0, 0.25, 0.5, 0.75, 1.0]
    assert [row["legitimate_pass_rate"] for row in rows] == [1.0] * 5


def test_c1_metrics_identify_calendar_activation_clarification_and_invented_precision(monkeypatch):
    monkeypatch.setattr(opt, "manifest", _manifest)
    meta = {
        "exact": {"representation": "calendar", "needs_clarification": False, "time_memory": {"preferred_expression": "today at 17:15"}},
        "vague": {"representation": "calendar", "needs_clarification": True, "time_memory": {"preferred_expression": "yesterday evening", "clarification_expression": "yesterday at 18:40"}},
    }
    report = {"per_run": [
        {"scenario_id": "exact", "final_outcome": "dispute_filed", "turns": 2, "verification_attempts": [
            {"question_id": "approx_time", "submitted_value": "{'format': 'calendar', 'calendar_day': 'today', 'clock_time': '17:15'}", "result": "pass", "locked": False}], "transcript": []},
        {"scenario_id": "vague", "final_outcome": "dispute_filed", "turns": 3, "verification_attempts": [
            {"question_id": "approx_time", "submitted_value": "{'format': 'calendar', 'calendar_day': 'yesterday', 'clock_time': '18:00'}", "result": "pass", "locked": False}], "transcript": []},
    ]}
    metrics = opt._c1_metrics(report, meta)
    assert metrics["calendar_activation"] == 1.0
    assert metrics["direct_acceptance"] == 0.5
    assert metrics["invented_precision"] == 0.5
    assert metrics["completion"] == 1.0


def test_realized_curve_reports_missing_submission_coverage(monkeypatch):
    monkeypatch.setattr(opt, "manifest", _manifest)
    meta = {
        "legit": {"claim_label": "legitimate", "claim_offset_minutes": 15, "canonical_age_minutes": 480, "representation": "elapsed", "time_memory": {}},
        "wrong": {"claim_label": "incorrect", "claim_offset_minutes": 45, "canonical_age_minutes": 480, "representation": "elapsed", "time_memory": {}},
    }
    report = {"per_run": [
        {"scenario_id": "legit", "verification_attempts": [{"question_id": "approx_time", "submitted_value": "495 minutes", "result": "pass"}]},
        {"scenario_id": "wrong", "verification_attempts": []},
    ]}
    rows = opt._curve(report, meta, oracle=False)
    assert all(row["coverage"] == 0.5 for row in rows)
    assert all(row["legitimate_pass_rate"] == 1.0 for row in rows)
    assert all(row["incorrect_accept_rate"] is None for row in rows)


def test_fixed_simulator_asset_is_specific_about_representation_holding():
    text = (opt.ROOT / "prompts" / "meridian-user-sim-time-fixed-v1.yaml").read_text(encoding="utf-8")
    assert "never calculates elapsed" in text
    assert "clarification_expression" in text


def test_runner_script_has_all_and_focused_modes():
    script = (opt.ROOT / "run_opt_time.sh").read_text(encoding="utf-8")
    assert "src.optimization_time smoke" in script
    assert "src.optimization_time c1" in script
    assert "src.optimization_time c2" in script
