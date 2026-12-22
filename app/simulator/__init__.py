"""Order-status simulator package."""

from __future__ import annotations

from app.simulator.state import (
    OrderTimeline,
    build_order_timeline,
    compute_order_status,
    sim_elapsed_minutes,
)

compute_status = compute_order_status

__all__ = [
    "OrderTimeline",
    "build_order_timeline",
    "compute_order_status",
    "compute_status",
    "sim_elapsed_minutes",
]
