import pytest

from scripts import reanalyze_saved_results as reanalysis


def _runs(outcomes: dict[str, list[bool]]) -> list[dict]:
    return [{"scenario_id": s, "checks": {"outcome_match": ok}} for s, values in outcomes.items() for ok in values]


def test_committed_tables_match_the_saved_reports():
    assert reanalysis.DEFAULT_OUT.read_text(encoding="utf-8") == reanalysis.build()


def test_family_bootstrap_moves_a_scenario_and_its_variant_together():
    left = _runs({"a": [False], "a_opt_variant": [False], "b": [True], "b_opt_variant": [True]})
    right = _runs({"a": [True], "a_opt_variant": [True], "b": [True], "b_opt_variant": [True]})

    point, low, high = reanalysis.family_bootstrap(left, right)

    assert (point, low, high) == (0.5, 0.0, 1.0)


@pytest.mark.parametrize(
    ("raw", "minutes"),
    [
        ("{'format': 'elapsed', 'elapsed_value': 3, 'elapsed_unit': 'hours'}", 180),
        ("{'format': 'calendar', 'calendar_day': 'yesterday', 'calendar_date': '', 'clock_time': '18:40'}", 1130),
        ("3 hours ago", 180),
    ],
)
def test_submitted_time_is_read_from_the_structure_before_free_text(raw, minutes):
    assert reanalysis.submitted_minutes(raw, "2026-07-12T13:30:00") == pytest.approx(minutes)
