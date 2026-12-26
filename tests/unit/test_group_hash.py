"""Unit tests for canonical group-order confirmation hashing."""

from __future__ import annotations

import uuid

from app.rules.group_hash import compute_group_hash

GROUP_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")
HOST_ID = uuid.UUID("22222222-2222-2222-2222-222222222222")
GUEST_ID = uuid.UUID("33333333-3333-3333-3333-333333333333")
ITEM_1 = uuid.UUID("44444444-4444-4444-4444-444444444444")
ITEM_2 = uuid.UUID("55555555-5555-5555-5555-555555555555")


def test_group_hash_is_stable_and_order_independent() -> None:
    lines = [(ITEM_1, HOST_ID, "D1", 2, 100), (ITEM_2, GUEST_ID, "D2", 1, 50)]
    first = compute_group_hash(GROUP_ID, HOST_ID, "R1", lines)
    second = compute_group_hash(GROUP_ID, HOST_ID, "R1", list(reversed(lines)))
    assert first == second
    assert len(first) == 64


def test_group_hash_changes_for_content_attribution_price_and_group() -> None:
    base = compute_group_hash(GROUP_ID, HOST_ID, "R1", [(ITEM_1, HOST_ID, "D1", 2, 100)])
    assert base != compute_group_hash(GROUP_ID, HOST_ID, "R1", [(ITEM_1, HOST_ID, "D1", 3, 100)])
    assert base != compute_group_hash(GROUP_ID, HOST_ID, "R1", [(ITEM_1, HOST_ID, "D1", 2, 101)])
    assert base != compute_group_hash(GROUP_ID, HOST_ID, "R1", [(ITEM_1, GUEST_ID, "D1", 2, 100)])
    assert base != compute_group_hash(GROUP_ID, HOST_ID, "R2", [(ITEM_1, HOST_ID, "D1", 2, 100)])
    assert base != compute_group_hash(
        uuid.UUID("99999999-9999-9999-9999-999999999999"),
        HOST_ID,
        "R1",
        [(ITEM_1, HOST_ID, "D1", 2, 100)],
    )
