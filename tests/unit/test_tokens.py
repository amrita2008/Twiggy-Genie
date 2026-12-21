"""Unit tests for opaque token generation and hashing."""

from __future__ import annotations

from app.auth.tokens import generate_token, hash_token


def test_tokens_are_unique_and_hashed() -> None:
    first = generate_token()
    second = generate_token()
    assert first != second
    assert len(first) >= 32
    assert hash_token(first) != first.encode()
    assert hash_token(first) == hash_token(first)
    assert hash_token(first) != hash_token(second)
