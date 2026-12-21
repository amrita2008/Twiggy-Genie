from __future__ import annotations

import io
import json
import logging as std_logging
from collections.abc import Iterator
from typing import Any

import pytest
import structlog
from pydantic import SecretStr

from app.logging import REDACTED, configure_logging, parse_log_level


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    root = std_logging.getLogger()
    original_handlers = list(root.handlers)
    original_level = root.level
    yield
    root.handlers.clear()
    root.handlers.extend(original_handlers)
    root.setLevel(original_level)
    structlog.contextvars.clear_contextvars()


def _last_entry(stream: io.StringIO) -> dict[str, Any]:
    lines = [line for line in stream.getvalue().strip().splitlines() if line.strip()]
    assert lines, "expected at least one log line"
    entry: dict[str, Any] = json.loads(lines[-1])
    return entry


def test_logs_are_json_with_required_fields() -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream=stream)
    logger = structlog.get_logger("test")
    logger.info("hello", user_id="user-123")

    entry = _last_entry(stream)
    assert entry["event"] == "hello"
    assert entry["level"] == "info"
    assert entry["user_id"] == "user-123"
    assert "timestamp" in entry


def test_sensitive_keys_and_nested_values_are_redacted() -> None:
    stream = io.StringIO()
    configure_logging("DEBUG", stream=stream)
    logger = structlog.get_logger("test")
    logger.info(
        "config",
        password="hunter2-password",
        token="tok-value-123",
        api_key="key-value-456",
        authorization="Bearer token-value-789",
        database_url="postgresql+asyncpg://user:dbpass-value@db:5432/twiggy",
        x_api_key="x-key-value",
        nested={"gemini_api_key": "gem-value", "safe": "visible"},
        items=[{"refresh_token": "refresh-value"}],
        eval_token="eval-value",
        password_hash="hash-value",
    )

    entry = _last_entry(stream)
    assert entry["password"] == REDACTED
    assert entry["token"] == REDACTED
    assert entry["api_key"] == REDACTED
    assert entry["authorization"] == REDACTED
    assert entry["database_url"] == REDACTED
    assert entry["x_api_key"] == REDACTED
    assert entry["nested"]["gemini_api_key"] == REDACTED
    assert entry["nested"]["safe"] == "visible"
    assert entry["items"][0]["refresh_token"] == REDACTED
    assert entry["eval_token"] == REDACTED
    assert entry["password_hash"] == REDACTED

    raw = stream.getvalue()
    for secret in (
        "hunter2-password",
        "tok-value-123",
        "key-value-456",
        "token-value-789",
        "dbpass-value",
        "x-key-value",
        "gem-value",
        "refresh-value",
        "eval-value",
        "hash-value",
    ):
        assert secret not in raw


def test_metric_token_count_keys_are_not_redacted() -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream=stream)
    logger = structlog.get_logger("test")
    logger.info("usage", input_tokens=120, output_tokens=45, max_tokens=1000)

    entry = _last_entry(stream)
    assert entry["input_tokens"] == 120
    assert entry["output_tokens"] == 45
    assert entry["max_tokens"] == 1000


def test_credentials_in_free_text_are_redacted() -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream=stream)
    logger = structlog.get_logger("test")
    logger.info(
        "connecting",
        dsn="postgresql+asyncpg://user:dsn-secret@host:5432/db",
        note="postgresql+asyncpg://user:free-text-pass@host:5432/db",
        header="Bearer bearer-secret-token",
        basic="Basic dXNlcjpwYXNzd29yZA==",
    )

    entry = _last_entry(stream)
    assert entry["dsn"] == REDACTED
    assert "free-text-pass" not in entry["note"]
    assert "user:[REDACTED]@host:5432/db" in entry["note"]
    assert entry["header"] == "Bearer [REDACTED]"
    assert entry["basic"] == "Basic [REDACTED]"

    raw = stream.getvalue()
    assert "dsn-secret" not in raw
    assert "free-text-pass" not in raw
    assert "bearer-secret-token" not in raw
    assert "dXNlcjpwYXNzd29yZA==" not in raw


def test_secretstr_values_are_redacted() -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream=stream)
    logger = structlog.get_logger("test")
    logger.info(
        "settings",
        database_url=SecretStr("postgresql+asyncpg://u:secretstr-db-pass@h/db"),
        gemini_api_key=SecretStr("secretstr-gem-key"),
    )

    entry = _last_entry(stream)
    assert entry["database_url"] == REDACTED
    assert entry["gemini_api_key"] == REDACTED
    raw = stream.getvalue()
    assert "secretstr-db-pass" not in raw
    assert "secretstr-gem-key" not in raw


def test_exception_text_is_redacted() -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream=stream)
    logger = structlog.get_logger("test")
    try:
        raise ValueError("failed for postgresql+asyncpg://user:exception-pass@db/twiggy")
    except ValueError:
        logger.error("failure", exc_info=True)

    entry = _last_entry(stream)
    assert "ValueError" in entry["exception"]
    assert "exception-pass" not in stream.getvalue()
    assert REDACTED in entry["exception"]


def test_request_id_context_is_included() -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream=stream)
    logger = structlog.get_logger("test")
    structlog.contextvars.bind_contextvars(request_id="req-123")
    logger.info("with_context")
    structlog.contextvars.clear_contextvars()

    entry = _last_entry(stream)
    assert entry["request_id"] == "req-123"


def test_stdlib_logs_are_json_and_redacted() -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream=stream)
    std_logger = std_logging.getLogger("uvicorn.error")
    std_logger.warning("db url is %s", "postgresql+asyncpg://u:stdlib-pass@db/twiggy")

    entry = _last_entry(stream)
    assert entry["level"] == "warning"
    assert "stdlib-pass" not in stream.getvalue()
    assert REDACTED in entry["event"]


def test_loggers_that_include_query_strings_are_suppressed() -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream=stream)
    std_logging.getLogger("httpx2").info(
        "HTTP Request: GET http://testserver/healthz?token=secret-query"
    )
    std_logging.getLogger("uvicorn.access").info(
        '127.0.0.1:1234 - "GET /healthz?token=secret-query HTTP/1.1" 200'
    )
    std_logging.getLogger("app.test").info("app message still logs")

    output = stream.getvalue()
    assert "secret-query" not in output
    assert "app message still logs" in output


def test_parse_log_level() -> None:
    assert parse_log_level("info") == std_logging.INFO
    assert parse_log_level(" DEBUG ") == std_logging.DEBUG
    with pytest.raises(ValueError, match="Unsupported log level"):
        parse_log_level("LOUD")


def test_configure_logging_rejects_invalid_level() -> None:
    with pytest.raises(ValueError, match="Unsupported log level"):
        configure_logging("LOUD", stream=io.StringIO())
