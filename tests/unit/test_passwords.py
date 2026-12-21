"""Unit tests for password hashing and policy."""

from __future__ import annotations

from app.auth.passwords import (
    hash_password,
    password_policy_error,
    verify_password,
)


def test_hash_and_verify_round_trip() -> None:
    digest = hash_password("correct horse battery staple")
    assert digest != "correct horse battery staple"
    assert verify_password(digest, "correct horse battery staple")
    assert not verify_password(digest, "wrong password")


def test_password_policy_rejects_short_and_common() -> None:
    assert password_policy_error("short") is not None
    assert password_policy_error("password123") is not None
    assert password_policy_error("a-strong-enough-passphrase") is None
    assert not verify_password("not-a-hash", "anything")
