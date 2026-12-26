"""Deterministic group-order hash for confirmation binding."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Iterable

GroupHashItem = tuple[uuid.UUID, uuid.UUID, str, int, int]


def compute_group_hash(
    group_id: uuid.UUID,
    host_user_id: uuid.UUID,
    restaurant_id: str,
    items: Iterable[GroupHashItem],
) -> str:
    """SHA-256 over group identity and canonical attributed item lines.

    Each line carries the item id, owner id, dish id, quantity and current
    database price. Any content, attribution or price change changes the hash.
    """
    lines = sorted(
        (str(item_id), str(user_id), str(dish_id), int(qty), int(price))
        for item_id, user_id, dish_id, qty, price in items
    )
    payload = {
        "group_id": str(group_id),
        "host_user_id": str(host_user_id),
        "restaurant_id": restaurant_id,
        "items": [list(line) for line in lines],
    }
    encoded = json.dumps(payload, separators=(",", ":"), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
