"""Unit tests for the pure order-status simulator."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.domain.enums import OrderStatus
from app.simulator import build_order_timeline, compute_order_status, sim_elapsed_minutes

PLACED_AT = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
SIM_SPEED = 20.0
ETA_MIN = 30
TRAVEL_MIN = 4


def _at_sim_minutes(sim_minutes: float) -> datetime:
    return PLACED_AT + timedelta(minutes=sim_minutes / SIM_SPEED)


def test_sim_elapsed_minutes_scales_by_speed() -> None:
    assert sim_elapsed_minutes(PLACED_AT, _at_sim_minutes(5), SIM_SPEED) == pytest.approx(5)
    assert sim_elapsed_minutes(PLACED_AT, PLACED_AT, SIM_SPEED) == 0
    with pytest.raises(ValueError, match="sim_speed"):
        sim_elapsed_minutes(PLACED_AT, PLACED_AT, 0)


@pytest.mark.parametrize(
    ("sim_minutes", "expected"),
    [
        (0.0, OrderStatus.PLACED),
        (0.999, OrderStatus.PLACED),
        (1.0, OrderStatus.ACCEPTED),
        (2.999, OrderStatus.ACCEPTED),
        (3.0, OrderStatus.PREPARING),
        (25.999, OrderStatus.PREPARING),
        (26.0, OrderStatus.OUT_FOR_DELIVERY),
        (29.999, OrderStatus.OUT_FOR_DELIVERY),
        (30.0, OrderStatus.DELIVERED),
        (100.0, OrderStatus.DELIVERED),
    ],
)
def test_compute_order_status_transitions(sim_minutes: float, expected: OrderStatus) -> None:
    status = compute_order_status(
        PLACED_AT,
        ETA_MIN,
        TRAVEL_MIN,
        None,
        _at_sim_minutes(sim_minutes),
        SIM_SPEED,
    )
    assert status is expected


def test_cancelled_overrides_computed_status() -> None:
    cancelled_at = _at_sim_minutes(1.5)
    status = compute_order_status(
        PLACED_AT,
        ETA_MIN,
        TRAVEL_MIN,
        cancelled_at,
        _at_sim_minutes(40),
        SIM_SPEED,
    )
    assert status is OrderStatus.CANCELLED


def test_timeline_events_are_idempotent_schedule() -> None:
    timeline = build_order_timeline(
        PLACED_AT,
        ETA_MIN,
        TRAVEL_MIN,
        None,
        _at_sim_minutes(26.5),
        SIM_SPEED,
    )
    assert timeline.status is OrderStatus.OUT_FOR_DELIVERY
    assert [status for status, _at in timeline.events] == [
        OrderStatus.PLACED,
        OrderStatus.ACCEPTED,
        OrderStatus.PREPARING,
        OrderStatus.OUT_FOR_DELIVERY,
    ]
    assert timeline.events[0][1] == PLACED_AT
    assert timeline.events[1][1] == _at_sim_minutes(1)
    assert timeline.events[2][1] == _at_sim_minutes(3)
    assert timeline.events[3][1] == _at_sim_minutes(26)
    assert timeline.eta_minutes_remaining == 4


def test_timeline_reaches_delivered_and_cancelled() -> None:
    delivered = build_order_timeline(
        PLACED_AT,
        ETA_MIN,
        TRAVEL_MIN,
        None,
        _at_sim_minutes(35),
        SIM_SPEED,
    )
    assert delivered.status is OrderStatus.DELIVERED
    assert delivered.eta_minutes_remaining == 0
    assert [status for status, _at in delivered.events] == [
        OrderStatus.PLACED,
        OrderStatus.ACCEPTED,
        OrderStatus.PREPARING,
        OrderStatus.OUT_FOR_DELIVERY,
        OrderStatus.DELIVERED,
    ]

    cancelled_at = _at_sim_minutes(2)
    cancelled = build_order_timeline(
        PLACED_AT,
        ETA_MIN,
        TRAVEL_MIN,
        cancelled_at,
        _at_sim_minutes(40),
        SIM_SPEED,
    )
    assert cancelled.status is OrderStatus.CANCELLED
    assert cancelled.eta_minutes_remaining == 0
    assert [status for status, _at in cancelled.events] == [
        OrderStatus.PLACED,
        OrderStatus.ACCEPTED,
        OrderStatus.CANCELLED,
    ]
    assert cancelled.events[-1][1] == cancelled_at
