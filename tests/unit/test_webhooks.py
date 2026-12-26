"""Unit tests for the webhook service — signing logic."""

from __future__ import annotations

import hashlib
import hmac
import json


def test_sign_payload() -> None:
    from app.services.webhooks import sign_payload

    payload = {"event": "order.placed", "data": {"order_id": "123"}}
    secret = "test-secret"
    sig = sign_payload(payload, secret)
    expected = hmac.new(
        secret.encode("utf-8"),
        json.dumps(payload, default=str, sort_keys=True).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    assert sig == expected


def test_sign_payload_deterministic() -> None:
    from app.services.webhooks import sign_payload

    payload = {"event": "order.cancelled", "data": {"order_id": "456"}}
    secret = "another-secret"
    sig1 = sign_payload(payload, secret)
    sig2 = sign_payload(payload, secret)
    assert sig1 == sig2


def test_sign_payload_differs_with_secret() -> None:
    from app.services.webhooks import sign_payload

    payload = {"event": "order.placed", "data": {"order_id": "789"}}
    sig1 = sign_payload(payload, "secret-1")
    sig2 = sign_payload(payload, "secret-2")
    assert sig1 != sig2


def test_sign_payload_empty_secret() -> None:
    from app.services.webhooks import sign_payload

    payload = {"event": "test", "data": {}}
    sig = sign_payload(payload, "")
    expected = hmac.new(
        b"",
        json.dumps(payload, default=str, sort_keys=True).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    assert sig == expected
