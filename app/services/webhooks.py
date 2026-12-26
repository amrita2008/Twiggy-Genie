"""HMAC-signed webhook delivery to n8n (fire-and-forget)."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import uuid
from typing import Any

import structlog

from app.config import Settings

logger = structlog.get_logger(__name__)

WEBHOOK_TIMEOUT_SECONDS = 2.0


def sign_payload(payload: dict[str, Any], secret: str) -> str:
    """Compute HMAC-SHA256 signature for a webhook payload."""
    body = json.dumps(payload, default=str, sort_keys=True)
    return hmac.new(
        secret.encode("utf-8"),
        body.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


async def deliver_webhook(
    settings: Settings,
    event: str,
    payload: dict[str, Any],
    *,
    webhook_url: str | None = None,
    webhook_secret: str | None = None,
) -> bool:
    """Fire-and-forget webhook delivery. Returns True on success, False on failure.

    Never blocks the caller. Never logs secrets or sensitive payload fields.
    """
    url = webhook_url or (
        settings.n8n_webhook_url.get_secret_value()
        if settings.n8n_webhook_url is not None
        else None
    )
    if not url:
        logger.debug("webhook_skipped", event_name=event, reason="no_url")
        return False

    secret = webhook_secret or (
        settings.n8n_webhook_secret.get_secret_value()
        if settings.n8n_webhook_secret is not None
        else ""
    )
    full_payload = {
        "event": event,
        "id": str(uuid.uuid4()),
        "timestamp": __import__("datetime")
        .datetime.now(__import__("datetime").timezone.utc)
        .isoformat(),
        "data": payload,
    }

    signature = sign_payload(full_payload, secret) if secret else None

    headers = {"Content-Type": "application/json"}
    if signature:
        headers["X-Webhook-Signature"] = f"sha256={signature}"

    try:
        import httpx

        async with httpx.AsyncClient(timeout=WEBHOOK_TIMEOUT_SECONDS) as client:
            resp = await client.post(url, json=full_payload, headers=headers)
            if resp.status_code < 300:
                logger.info("webhook_delivered", event_name=event, status=resp.status_code)
                return True
            logger.warning("webhook_failed", event_name=event, status=resp.status_code)
            return False
    except Exception as exc:
        logger.warning("webhook_error", event_name=event, error_type=type(exc).__name__)
        return False


async def fire_and_forget(
    settings: Settings,
    event: str,
    payload: dict[str, Any],
) -> None:
    """Schedule webhook delivery without awaiting. Never blocks."""
    _task = asyncio.create_task(deliver_webhook(settings, event, payload))
    _ = _task
