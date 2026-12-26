"""Unit tests for the sliding-window rate limiter used by REST, MCP and chat."""

from __future__ import annotations

from app.rate_limit import SlidingWindowLimiter


def test_sliding_window_allows_limit_then_rejects_with_retry_after() -> None:
    limiter = SlidingWindowLimiter(window_seconds=60.0)
    assert limiter.allow("user-a", limit=2, now=100.0) == (True, 0)
    assert limiter.allow("user-a", limit=2, now=100.5) == (True, 0)
    allowed, retry_after = limiter.allow("user-a", limit=2, now=100.6)
    assert allowed is False
    assert retry_after == 60


def test_sliding_window_resets_after_window_and_reset_clears_one_key() -> None:
    limiter = SlidingWindowLimiter(window_seconds=60.0)
    assert limiter.allow("user-a", limit=2, now=100.0)[0] is True
    assert limiter.allow("user-a", limit=2, now=100.5)[0] is True
    assert limiter.allow("user-a", limit=2, now=100.6)[0] is False
    # After the first timestamp leaves the window, one slot is available again.
    assert limiter.allow("user-a", limit=2, now=160.1)[0] is True
    # A different key keeps an independent bucket.
    assert limiter.allow("user-b", limit=2, now=100.6)[0] is True
    limiter.reset("user-a")
    assert limiter.allow("user-a", limit=1, now=100.6)[0] is True
    limiter.reset()
    assert limiter.allow("user-b", limit=1, now=100.7)[0] is True
