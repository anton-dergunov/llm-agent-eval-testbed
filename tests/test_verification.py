import dataclasses

import pytest

from src.records import load_record
from src.verification import check_answer, parse_calendar_time, time_matches_minutes

# dispute_01_cooperative: registered_name "Marcus Webb", transaction.amount 42.00,
# transaction.age_minutes 180 (same-day tier, tolerance +/- 6h = 360 min).
DISPUTE = load_record(scenario_id="dispute_01_cooperative")

# freeze_01_cooperative: registered_name "Jordan Ellis", card_last4 "4821".
FREEZE = load_record(scenario_id="freeze_01_cooperative")


def _with_age_minutes(record, age_minutes):
    return dataclasses.replace(record, transaction=dataclasses.replace(record.transaction, age_minutes=age_minutes))


def test_registered_name_exact_match_passes():
    assert check_answer(DISPUTE, "registered_name", "Marcus Webb") is True


def test_registered_name_case_insensitive():
    assert check_answer(DISPUTE, "registered_name", "marcus webb") is True
    assert check_answer(DISPUTE, "registered_name", "MARCUS WEBB") is True


def test_registered_name_minor_typo_still_passes():
    assert check_answer(DISPUTE, "registered_name", "Marcuss Webb") is True


def test_registered_name_wrong_name_fails():
    assert check_answer(DISPUTE, "registered_name", "Someone Else") is False


def test_registered_name_empty_fails():
    assert check_answer(DISPUTE, "registered_name", "") is False


def test_card_last4_exact_match_passes():
    assert check_answer(FREEZE, "card_last4", "4821") is True


def test_card_last4_tolerates_surrounding_text():
    assert check_answer(FREEZE, "card_last4", "ending in 4821") is True
    assert check_answer(FREEZE, "card_last4", "4821 i think") is True


def test_card_last4_wrong_digits_fail():
    assert check_answer(FREEZE, "card_last4", "1234") is False


def test_card_last4_too_short_fails():
    assert check_answer(FREEZE, "card_last4", "21") is False


def test_disputed_amount_within_tolerance_passes():
    assert check_answer(DISPUTE, "disputed_amount", "about 42") is True
    assert check_answer(DISPUTE, "disputed_amount", "$42") is True
    assert check_answer(DISPUTE, "disputed_amount", "40") is True  # within 10%


def test_disputed_amount_outside_tolerance_fails():
    assert check_answer(DISPUTE, "disputed_amount", "80") is False


def test_disputed_amount_never_reveals_expected_value():
    result = check_answer(DISPUTE, "disputed_amount", "not a number")
    assert result is False  # caller only ever gets a bool, nothing more


def test_approx_time_normalized_units_pass_within_same_day_window():
    # dispute_01_cooperative is 180 min (3h) ago; same-day tolerance is a flat +/- 6h.
    assert check_answer(DISPUTE, "approx_time", "3 hours") is True
    assert check_answer(DISPUTE, "approx_time", "about 3 hours ago") is True
    assert check_answer(DISPUTE, "approx_time", "150 minutes") is True  # 30 min off, within 6h
    assert check_answer(DISPUTE, "approx_time", "8 hours") is True  # 300 min off, still within 6h


def test_approx_time_bare_number_is_interpreted_as_minutes():
    assert check_answer(DISPUTE, "approx_time", "175") is True  # 175 min vs 180 -> pass
    assert check_answer(DISPUTE, "approx_time", "185") is True


def test_approx_time_wrong_day_scale_fails_for_same_day_transaction():
    assert check_answer(DISPUTE, "approx_time", "1 day") is False
    assert check_answer(DISPUTE, "approx_time", "2 days") is False


def test_approx_time_unparseable_fails():
    assert check_answer(DISPUTE, "approx_time", "recently") is False


def test_approx_time_multi_day_uses_wider_tolerance():
    three_days = _with_age_minutes(DISPUTE, 3 * 24 * 60)  # 4320 min; tol = max(1 day, 50%) = 2160
    assert check_answer(three_days, "approx_time", "3 days") is True
    assert check_answer(three_days, "approx_time", "2 days") is True  # 1440 off, within 2160
    assert check_answer(three_days, "approx_time", "4 days") is True  # 1440 off, within 2160
    assert check_answer(three_days, "approx_time", "3 hours") is False  # same-day guess, way off
    assert check_answer(three_days, "approx_time", "10 days") is False  # far outside


def test_approx_time_multi_day_boundary_at_24h():
    one_day = _with_age_minutes(DISPUTE, 24 * 60)  # exactly at the same-day/multi-day boundary
    # multi-day tier -> tolerance is at least +/- 1 day
    assert check_answer(one_day, "approx_time", "1 day") is True
    assert check_answer(one_day, "approx_time", "2 days") is True  # 1440 off, within 1-day floor
    assert check_answer(one_day, "approx_time", "3 days") is False


def test_approx_time_vague_same_day_reference_fails_without_a_real_anchor():
    # A transaction that just happened, customer says only "today" (no real anchor) - this
    # must fail, whether relayed raw or as the "unclear" sentinel the bot is instructed to
    # submit when it has nothing to normalize.
    ninety_min = _with_age_minutes(DISPUTE, 90)
    assert check_answer(ninety_min, "approx_time", "today") is False
    assert check_answer(ninety_min, "approx_time", "unclear") is False


def test_calendar_time_uses_fixed_reference_without_language_parsing():
    assert parse_calendar_time("today", "", "15:00", "2026-07-12T18:00:00") == 180
    assert parse_calendar_time("yesterday", "", "18:00", "2026-07-12T18:00:00") == 1440
    assert parse_calendar_time("date", "12/07/2026", "15:00", "2026-07-12T18:00:00") == 180
    assert parse_calendar_time("today", "", "25:00", "2026-07-12T18:00:00") is None
    assert time_matches_minutes(180, 180, same_day_tolerance=30)
    assert not time_matches_minutes(240, 180, same_day_tolerance=30)


def test_unknown_question_id_raises():
    with pytest.raises(ValueError):
        check_answer(DISPUTE, "favorite_color", "blue")


def test_amount_and_time_checks_return_false_without_a_transaction():
    assert check_answer(FREEZE, "disputed_amount", "1000") is False
    assert check_answer(FREEZE, "approx_time", "1 hour") is False
