"""Restaurant opening-hours checks in Asia/Kolkata."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta, timezone

from app.db.models import Restaurant

# India has no daylight saving time, so a fixed +05:30 zone matches Asia/Kolkata.
KOLKATA_TZ = timezone(timedelta(hours=5, minutes=30), "IST")


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def local_time(now: datetime | None = None) -> time:
    """Return the current wall-clock time in Asia/Kolkata."""
    current = datetime.now(KOLKATA_TZ) if now is None else _as_utc(now).astimezone(KOLKATA_TZ)
    return current.time().replace(tzinfo=None)


def is_within_hours(
    opens_at: time | None,
    closes_at: time | None,
    *,
    now: datetime | None = None,
) -> bool:
    """Return True when ``now`` is inside the opening window.

    Windows that cross midnight (for example 18:00-02:00) are supported.
    When both boundaries are absent, the window is unrestricted.
    """
    if opens_at is None or closes_at is None:
        return True
    current = local_time(now)
    if opens_at <= closes_at:
        return opens_at <= current < closes_at
    return current >= opens_at or current < closes_at


def restaurant_is_open(
    is_open: bool,
    opens_at: time | None,
    closes_at: time | None,
    *,
    now: datetime | None = None,
) -> bool:
    """Return True when the restaurant flag is open and hours allow it."""
    return bool(is_open) and is_within_hours(opens_at, closes_at, now=now)


def is_restaurant_open(restaurant: Restaurant, *, now: datetime | None = None) -> bool:
    """Return the effective open state for a Restaurant row."""
    return restaurant_is_open(
        restaurant.is_open,
        restaurant.opens_at,
        restaurant.closes_at,
        now=now,
    )
