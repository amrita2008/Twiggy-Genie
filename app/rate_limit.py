"""In-memory rate limiting for authentication endpoints and MCP tool calls.

These limiters are per process. If the application runs several workers or
replicas, a shared backend such as Redis is required for global limits.
"""

from __future__ import annotations

import math
import time
from collections import defaultdict, deque

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import Settings
from app.errors import error_response


class SlidingWindowLimiter:
    """Per-key sliding-window limiter shared by all sessions in this process."""

    def __init__(self, window_seconds: float = 60.0) -> None:
        self._window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def allow(
        self,
        key: str,
        *,
        limit: int,
        now: float | None = None,
    ) -> tuple[bool, int]:
        """Record one call and return ``(allowed, retry_after_seconds)``."""
        current = time.monotonic() if now is None else now
        bucket = self._buckets[key]
        cutoff = current - self._window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            retry_after = max(1, math.ceil(bucket[0] + self._window_seconds - current))
            return False, retry_after
        bucket.append(current)
        return True, 0

    def reset(self, key: str | None = None) -> None:
        """Clear one key or the whole limiter (used on reset and in tests)."""
        if key is None:
            self._buckets.clear()
        else:
            self._buckets.pop(key, None)


_PATH_LIMITS: dict[tuple[str, str], str] = {
    ("POST", "/api/auth/signup"): "rate_limit_login_per_min",
    ("POST", "/api/auth/login"): "rate_limit_login_per_min",
    ("POST", "/api/auth/forgot-password"): "rate_limit_password_reset_per_min",
    ("POST", "/api/auth/reset-password"): "rate_limit_password_reset_per_min",
    ("POST", "/api/eval/token"): "rate_limit_eval_token_per_min",
}


class RateLimitMiddleware:
    """Apply per-IP request limits to a small set of sensitive endpoints."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self._settings = settings
        self._buckets: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "")).upper()
        path = str(scope.get("path", ""))
        setting_name = _PATH_LIMITS.get((method, path))
        if setting_name is None:
            await self.app(scope, receive, send)
            return

        limit = int(getattr(self._settings, setting_name))
        client = scope.get("client")
        client_ip = client[0] if isinstance(client, tuple) and client else "unknown"
        key = (path, client_ip)
        now = time.monotonic()
        bucket = self._buckets[key]
        while bucket and now - bucket[0] >= 60.0:
            bucket.popleft()
        if len(bucket) >= limit:
            retry_after = max(1, math.ceil(bucket[0] + 60.0 - now))
            response = JSONResponse(
                status_code=429,
                content=error_response(
                    "RATE_LIMITED",
                    "Too many requests",
                    {"retry_after_seconds": retry_after},
                ),
                headers={"Retry-After": str(retry_after)},
            )
            await response(scope, receive, send)
            return
        bucket.append(now)
        await self.app(scope, receive, send)
