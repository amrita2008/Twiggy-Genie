"""Unit tests for restaurant opening hours in Asia/Kolkata."""

from __future__ import annotations

from datetime import UTC, datetime, time

from app.rules.hours import is_within_hours, local_time, restaurant_is_open


def test_normal_opening_window_uses_kolkata_time() -> None:
    opens = time(10, 0)
    closes = time(23, 0)
    # 05:00 UTC is 10:30 IST.
    assert is_within_hours(opens, closes, now=datetime(2026, 1, 1, 5, 0, tzinfo=UTC))
    # 17:29 UTC is 22:59 IST.
    assert is_within_hours(opens, closes, now=datetime(2026, 1, 1, 17, 29, tzinfo=UTC))
    # 17:30 UTC is 23:00 IST, the closing boundary.
    assert not is_within_hours(opens, closes, now=datetime(2026, 1, 1, 17, 30, tzinfo=UTC))
    # 04:29 UTC is 09:59 IST.
    assert not is_within_hours(opens, closes, now=datetime(2026, 1, 1, 4, 29, tzinfo=UTC))


def test_cross_midnight_window() -> None:
    opens = time(18, 0)
    closes = time(2, 0)
    # 12:29 UTC is 17:59 IST.
    assert not is_within_hours(opens, closes, now=datetime(2026, 1, 1, 12, 29, tzinfo=UTC))
    # 12:30 UTC is 18:00 IST.
    assert is_within_hours(opens, closes, now=datetime(2026, 1, 1, 12, 30, tzinfo=UTC))
    # 20:29 UTC is 01:59 IST next day.
    assert is_within_hours(opens, closes, now=datetime(2026, 1, 1, 20, 29, tzinfo=UTC))
    # 20:30 UTC is 02:00 IST next day, the closing boundary.
    assert not is_within_hours(opens, closes, now=datetime(2026, 1, 1, 20, 30, tzinfo=UTC))


def test_closed_flag_and_missing_hours() -> None:
    noon_ist = datetime(2026, 1, 1, 6, 30, tzinfo=UTC)
    assert restaurant_is_open(True, None, None, now=noon_ist) is True
    assert restaurant_is_open(False, None, None, now=noon_ist) is False
    assert restaurant_is_open(True, time(10, 0), time(23, 0), now=noon_ist) is True
    assert restaurant_is_open(False, time(10, 0), time(23, 0), now=noon_ist) is False


def test_local_time_converts_utc_to_kolkata() -> None:
    assert local_time(datetime(2026, 1, 1, 20, 30, tzinfo=UTC)) == time(2, 0)
    naive = datetime(2026, 1, 1, 20, 30)
    assert local_time(naive) == time(2, 0)
