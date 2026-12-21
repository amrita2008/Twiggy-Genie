"""Small in-memory per-IP rate limiter for authentication endpoints."""

from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import Settings
from app.errors import error_response

_PATH_LIMITS: dict[tuple[str, str], str] = {
    ("POST", "/api/auth/signup"): "rate_limit_login_per_min",
    ("POST", "/api/auth/login"): "rate_limit_login_per_min",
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
            response = JSONResponse(
                status_code=429,
                content=error_response("RATE_LIMITED", "Too many requests"),
                headers={"Retry-After": "60"},
            )
            await response(scope, receive, send)
            return
        bucket.append(now)
        await self.app(scope, receive, send)
