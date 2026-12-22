"""Unit tests for deterministic confirmation cart hashing."""

from __future__ import annotations

import uuid

from app.rules.cart_hash import compute_cart_hash

USER_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")
OTHER_USER_ID = uuid.UUID("22222222-2222-2222-2222-222222222222")


def test_cart_hash_is_order_independent_and_stable() -> None:
    first = compute_cart_hash(USER_ID, "R001", [("D0002", 1, 200), ("D0001", 2, 150)])
    second = compute_cart_hash(USER_ID, "R001", [("D0001", 2, 150), ("D0002", 1, 200)])
    assert first == second
    assert len(first) == 64
    assert first == compute_cart_hash(USER_ID, "R001", [("D0002", 1, 200), ("D0001", 2, 150)])


def test_cart_hash_changes_with_any_cart_component() -> None:
    base = compute_cart_hash(USER_ID, "R001", [("D0001", 1, 150)])
    assert compute_cart_hash(OTHER_USER_ID, "R001", [("D0001", 1, 150)]) != base
    assert compute_cart_hash(USER_ID, "R002", [("D0001", 1, 150)]) != base
    assert compute_cart_hash(USER_ID, "R001", [("D0001", 2, 150)]) != base
    assert compute_cart_hash(USER_ID, "R001", [("D0001", 1, 151)]) != base
    assert compute_cart_hash(USER_ID, "R001", []) != base
    assert compute_cart_hash(USER_ID, None, []) != base
