"""Deterministic cart hash for confirmation binding."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Iterable

CartHashLine = tuple[str, int, int]


def compute_cart_hash(
    user_id: uuid.UUID,
    restaurant_id: str | None,
    items: Iterable[CartHashLine],
) -> str:
    """SHA-256 over user, restaurant and sorted (dish_id, qty, unit price).

    The serialization is canonical JSON so preview and placement compute the
    same value from the same database state.
    """
    lines = sorted((str(dish_id), int(qty), int(price)) for dish_id, qty, price in items)
    payload = {
        "user_id": str(user_id),
        "restaurant_id": restaurant_id,
        "items": [[dish_id, qty, price] for dish_id, qty, price in lines],
    }
    encoded = json.dumps(payload, separators=(",", ":"), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
