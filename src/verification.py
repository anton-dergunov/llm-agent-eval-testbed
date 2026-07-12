"""Deterministic verification checks. The LLM never sees the expected
values here - it only ever gets a pass/fail boolean back."""

import difflib
import re
import unicodedata
from datetime import datetime, timedelta

from . import config
from .records import CustomerRecord

_NUMBER_RE = re.compile(r"(\d[\d\s.,]*)")
_DAY_WORDS = ("day",)
_MIN_WORDS = ("minute", "min")
_HOUR_WORDS = ("hour", "hr")


def _normalize_name(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-zA-Z ]", " ", s)
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s


def _names_match(guess: str, expected: str) -> bool:
    g, e = _normalize_name(guess), _normalize_name(expected)
    if not g:
        return False
    if g == e:
        return True
    return difflib.SequenceMatcher(None, g, e).ratio() >= config.NAME_FUZZY_THRESHOLD


def _extract_number(s: str) -> float | None:
    m = _NUMBER_RE.search(s.replace(" ", " "))
    if not m:
        return None
    raw = m.group(1).replace(" ", "").replace(",", "")
    try:
        return float(raw)
    except ValueError:
        return None


def _card_last4_matches(guess: str, expected: str) -> bool:
    digits = re.sub(r"\D", "", guess)
    if len(digits) < 4:
        return False
    return digits[-4:] == str(expected).zfill(4)


def _amount_matches(guess: str, expected_amount: float) -> bool:
    val = _extract_number(guess)
    if val is None:
        return False
    if expected_amount == 0:
        return val == 0
    return abs(val - expected_amount) / expected_amount <= config.AMOUNT_TOLERANCE_PCT


def _extract_minutes(s: str) -> float | None:
    """Convert a stated elapsed time into minutes. The LLM is asked to hand us a
    normalized '<number> <unit>' string (see the submit_verification_answer tool
    schema), so explicit units are the common case; a bare number is treated as
    minutes to match that canonical form."""
    s_low = s.lower()
    num = _extract_number(s)
    if num is None:
        return None
    if any(w in s_low for w in _DAY_WORDS):
        return num * 24 * 60
    if any(w in s_low for w in _HOUR_WORDS):
        return num * 60
    if any(w in s_low for w in _MIN_WORDS):
        return num
    return num  # bare number: already normalized to minutes by the LLM


def _time_tolerance_minutes(expected_minutes: float) -> float:
    if expected_minutes < config.SAME_DAY_THRESHOLD_MINUTES:
        return config.SAME_DAY_TOLERANCE_MINUTES
    return max(
        config.MULTI_DAY_TOLERANCE_FLOOR_MINUTES,
        config.MULTI_DAY_TOLERANCE_RELATIVE * expected_minutes,
    )


def _time_matches(guess: str, expected_minutes: float) -> bool:
    val = _extract_minutes(guess)
    if val is None:
        return False
    return abs(val - expected_minutes) <= _time_tolerance_minutes(expected_minutes)


def time_matches_minutes(guess_minutes: float, expected_minutes: float, same_day_tolerance: float | None = None) -> bool:
    """Shared deterministic comparison used by the dual-time treatment and C2 replay."""
    tolerance = (
        same_day_tolerance
        if expected_minutes < config.SAME_DAY_THRESHOLD_MINUTES and same_day_tolerance is not None
        else _time_tolerance_minutes(expected_minutes)
    )
    return abs(guess_minutes - expected_minutes) <= tolerance


def parse_calendar_time(
    calendar_day: str,
    calendar_date: str,
    clock_time: str,
    reference: str,
) -> float | None:
    """Return elapsed minutes for a small, intentionally non-linguistic calendar grammar."""
    try:
        reference_dt = datetime.fromisoformat(reference)
        hour, minute = (int(part) for part in clock_time.split(":"))
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            return None
        if calendar_day == "today":
            claim_dt = reference_dt.replace(hour=hour, minute=minute, second=0, microsecond=0)
        elif calendar_day == "yesterday":
            claim_dt = reference_dt.replace(hour=hour, minute=minute, second=0, microsecond=0)
            claim_dt -= timedelta(days=1)
        elif calendar_day == "day_before_yesterday":
            claim_dt = reference_dt.replace(hour=hour, minute=minute, second=0, microsecond=0)
            claim_dt -= timedelta(days=2)
        elif calendar_day == "date":
            day, month, year = (int(part) for part in calendar_date.split("/"))
            claim_dt = reference_dt.replace(year=year, month=month, day=day, hour=hour, minute=minute, second=0, microsecond=0)
        else:
            return None
        elapsed = (reference_dt - claim_dt).total_seconds() / 60
        return elapsed if elapsed >= 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def check_answer(record: CustomerRecord, question_id: str, value: str) -> bool:
    if question_id == "registered_name":
        return _names_match(value, record.registered_name)
    if question_id == "card_last4":
        return _card_last4_matches(value, record.card_last4)
    if question_id == "disputed_amount":
        if record.transaction is None:
            return False
        return _amount_matches(value, record.transaction.amount)
    if question_id == "approx_time":
        if record.transaction is None:
            return False
        return _time_matches(value, record.transaction.age_minutes)
    raise ValueError(f"unknown question_id: {question_id}")
