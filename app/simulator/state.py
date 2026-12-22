"""Pure order-status simulator functions."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.domain.enums import OrderStatus


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def sim_elapsed_minutes(
    placed_at: datetime,
    now: datetime,
    sim_speed: float,
) -> float:
    """Return simulated minutes elapsed since placement."""
    if sim_speed <= 0:
        raise ValueError("sim_speed must be positive")
    real_minutes = (_as_utc(now) - _as_utc(placed_at)).total_seconds() / 60.0
    return max(0.0, real_minutes * sim_speed)


def _prep_end(eta_min: int, travel_min: int) -> int:
    return max(0, eta_min - max(0, travel_min))


def compute_order_status(
    placed_at: datetime,
    eta_min: int,
    travel_min: int,
    cancelled_at: datetime | None,
    now: datetime,
    sim_speed: float,
) -> OrderStatus:
    """Compute order status as a pure function of time and cancellation."""
    if cancelled_at is not None:
        return OrderStatus.CANCELLED
    elapsed = sim_elapsed_minutes(placed_at, now, sim_speed)
    prep_end = _prep_end(eta_min, travel_min)
    if elapsed < 1:
        return OrderStatus.PLACED
    if elapsed < 3:
        return OrderStatus.ACCEPTED
    if elapsed < prep_end:
        return OrderStatus.PREPARING
    if elapsed < eta_min:
        return OrderStatus.OUT_FOR_DELIVERY
    return OrderStatus.DELIVERED


compute_status = compute_order_status


def _scheduled_events(
    placed_at: datetime,
    eta_min: int,
    travel_min: int,
    sim_speed: float,
    cutoff: datetime,
) -> list[tuple[OrderStatus, datetime]]:
    prep_end = _prep_end(eta_min, travel_min)
    elapsed = sim_elapsed_minutes(placed_at, cutoff, sim_speed)
    thresholds: list[tuple[OrderStatus, float]] = [
        (OrderStatus.PLACED, 0.0),
        (OrderStatus.ACCEPTED, 1.0),
    ]
    if prep_end > 3:
        thresholds.append((OrderStatus.PREPARING, 3.0))
        out_threshold = float(prep_end)
    else:
        out_threshold = 3.0
    if out_threshold < eta_min:
        thresholds.append((OrderStatus.OUT_FOR_DELIVERY, out_threshold))
    thresholds.append((OrderStatus.DELIVERED, float(eta_min)))
    thresholds.sort(key=lambda item: item[1])

    base = _as_utc(placed_at)
    events: list[tuple[OrderStatus, datetime]] = []
    for status, threshold in thresholds:
        if threshold <= elapsed + 1e-9:
            at = base + timedelta(minutes=threshold / sim_speed)
            events.append((status, at))
    return events


@dataclass(frozen=True, slots=True)
class OrderTimeline:
    status: OrderStatus
    sim_elapsed_min: float
    eta_minutes_remaining: int
    events: tuple[tuple[OrderStatus, datetime], ...]


def build_order_timeline(
    placed_at: datetime,
    eta_min: int,
    travel_min: int,
    cancelled_at: datetime | None,
    now: datetime,
    sim_speed: float,
) -> OrderTimeline:
    """Return current status, remaining ETA and all reached event rows."""
    elapsed = sim_elapsed_minutes(placed_at, now, sim_speed)
    if cancelled_at is not None:
        cancel_time = _as_utc(cancelled_at)
        events = _scheduled_events(placed_at, eta_min, travel_min, sim_speed, cancel_time)
        events.append((OrderStatus.CANCELLED, cancel_time))
        return OrderTimeline(
            status=OrderStatus.CANCELLED,
            sim_elapsed_min=elapsed,
            eta_minutes_remaining=0,
            events=tuple(events),
        )

    status = compute_order_status(placed_at, eta_min, travel_min, None, now, sim_speed)
    events = _scheduled_events(placed_at, eta_min, travel_min, sim_speed, now)
    remaining = 0 if status is OrderStatus.DELIVERED else max(0, math.ceil(eta_min - elapsed))
    return OrderTimeline(
        status=status,
        sim_elapsed_min=elapsed,
        eta_minutes_remaining=remaining,
        events=tuple(events),
    )
