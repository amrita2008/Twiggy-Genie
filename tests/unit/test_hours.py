"""Unit tests for restaurant opening hours in Asia/Kolkata."""

from __future__ import annotations

from datetime import UTC, datetime, time

from app.db.models import Restaurant
from app.rules.hours import (
    is_within_hours,
    local_time,
    next_opening_at,
    next_opening_for_restaurant,
    restaurant_is_open,
)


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


def test_next_opening_for_normal_and_overnight_windows() -> None:
    # 23:30 IST -> next day 10:00 IST.
    assert next_opening_at(
        time(10, 0), time(23, 0), now=datetime(2026, 1, 1, 18, 0, tzinfo=UTC)
    ) == datetime.fromisoformat("2026-01-02T10:00:00+05:30")
    # 09:00 IST -> today 10:00 IST.
    assert next_opening_at(
        time(10, 0), time(23, 0), now=datetime(2026, 1, 1, 3, 30, tzinfo=UTC)
    ) == datetime.fromisoformat("2026-01-01T10:00:00+05:30")
    # 01:00 IST is inside 18:00-02:00, so no next opening is needed.
    assert (
        next_opening_at(time(18, 0), time(2, 0), now=datetime(2026, 1, 1, 19, 30, tzinfo=UTC))
        is None
    )
    # 03:00 IST after an overnight window -> same day 18:00 IST.
    assert next_opening_at(
        time(18, 0), time(2, 0), now=datetime(2026, 1, 1, 21, 30, tzinfo=UTC)
    ) == datetime.fromisoformat("2026-01-02T18:00:00+05:30")
    # 17:00 IST before an overnight window -> today 18:00 IST.
    assert next_opening_at(
        time(18, 0), time(2, 0), now=datetime(2026, 1, 1, 11, 30, tzinfo=UTC)
    ) == datetime.fromisoformat("2026-01-01T18:00:00+05:30")
    assert next_opening_at(None, None) is None


def test_next_opening_for_disabled_restaurant_is_none() -> None:
    current = datetime(2026, 1, 1, 18, 0, tzinfo=UTC)
    disabled = Restaurant(
        id="R-DISABLED",
        name="Disabled",
        city="Pune",
        cuisines=["Veg"],
        lat=18.5,
        lng=73.8,
        is_open=False,
        opens_at=time(10, 0),
        closes_at=time(23, 0),
    )
    enabled = Restaurant(
        id="R-ENABLED",
        name="Enabled",
        city="Pune",
        cuisines=["Veg"],
        lat=18.5,
        lng=73.8,
        is_open=True,
        opens_at=time(10, 0),
        closes_at=time(23, 0),
    )
    assert next_opening_for_restaurant(disabled, now=current) is None
    assert next_opening_for_restaurant(enabled, now=current) is not None
