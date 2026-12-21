"""Structured JSON logging with sensitive-value redaction."""

from __future__ import annotations

import logging as std_logging
import re
import sys
from collections.abc import MutableMapping
from typing import Any, TextIO, cast

import structlog
from pydantic import SecretStr

REDACTED = "[REDACTED]"

_SENSITIVE_EXACT_KEYS = frozenset(
    {
        "token",
        "access_token",
        "refresh_token",
        "eval_token",
        "auth",
        "apikey",
        "authorization",
        "cookie",
        "set_cookie",
        "dsn",
        "database_url",
        "db_url",
    }
)
_SENSITIVE_KEY_FRAGMENTS = (
    "password",
    "passwd",
    "secret",
    "api_key",
    "authorization",
    "cookie",
    "credential",
    "database_url",
    "webhook_url",
    "private_key",
)
_URL_CREDENTIALS_PATTERN = re.compile(
    r"(?P<scheme>[A-Za-z][A-Za-z0-9+.\-]*://)(?P<user>[^/\s:@]*):(?P<password>[^@\s/]*)@"
)
_BEARER_PATTERN = re.compile(r"(?i)\b(?P<scheme>bearer)\s+[A-Za-z0-9._~+/=\-]+")
_AUTH_HEADER_PATTERN = re.compile(r"(?i)\b(?P<scheme>basic)\s+[A-Za-z0-9+/=]{8,}")

_FOREIGN_LOGGERS = (
    "uvicorn",
    "uvicorn.error",
    "uvicorn.access",
    "sqlalchemy.engine",
    "alembic",
)
# HTTP client logs include full URLs, which can contain tokens in query strings.
# Uvicorn access logs include the full request target with query strings.
_QUIET_LOGGERS = ("uvicorn.access", "httpx", "httpx2", "httpcore", "httpcore2")


def _is_sensitive_key(key: object) -> bool:
    normalized = str(key).lower().replace("-", "_")
    if normalized in _SENSITIVE_EXACT_KEYS:
        return True
    if normalized.endswith("_token") or normalized.endswith("_secret"):
        return True
    return any(fragment in normalized for fragment in _SENSITIVE_KEY_FRAGMENTS)


def _redact_string(value: str) -> str:
    redacted = _URL_CREDENTIALS_PATTERN.sub(
        lambda match: f"{match.group('scheme')}{match.group('user')}:{REDACTED}@",
        value,
    )
    redacted = _BEARER_PATTERN.sub(lambda match: f"{match.group('scheme')} {REDACTED}", redacted)
    return _AUTH_HEADER_PATTERN.sub(lambda match: f"{match.group('scheme')} {REDACTED}", redacted)


def _redact_value(value: Any) -> Any:
    if isinstance(value, SecretStr):
        return REDACTED
    if isinstance(value, dict):
        redacted: dict[Any, Any] = {}
        for key, item in value.items():
            if _is_sensitive_key(key):
                redacted[key] = REDACTED
            else:
                redacted[key] = _redact_value(item)
        return redacted
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, tuple):
        return [_redact_value(item) for item in value]
    if isinstance(value, str):
        return _redact_string(value)
    return value


def redact_sensitive_values(
    _logger: Any, _method_name: str, event_dict: MutableMapping[str, Any]
) -> dict[str, Any]:
    """structlog processor that removes secrets from keys, values and free text."""
    return cast(dict[str, Any], _redact_value(dict(event_dict)))


def parse_log_level(level: str) -> int:
    normalized = level.strip().upper()
    levels = std_logging.getLevelNamesMapping()
    value = levels.get(normalized)
    if not isinstance(value, int):
        raise ValueError(f"Unsupported log level: {level!r}")
    return value


def configure_logging(level: str = "INFO", *, stream: TextIO | None = None) -> None:
    """Configure structlog and stdlib logging to emit JSON with redaction."""
    log_level = parse_log_level(level)
    output: TextIO = stream if stream is not None else sys.stdout

    foreign_processors: list[Any] = [
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.format_exc_info,
        redact_sensitive_values,
    ]
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=foreign_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.JSONRenderer(),
        ],
    )

    handler = std_logging.StreamHandler(output)
    handler.setFormatter(formatter)

    root_logger = std_logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(log_level)

    for name in _FOREIGN_LOGGERS:
        logger = std_logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
        logger.setLevel(std_logging.NOTSET)

    for name in _QUIET_LOGGERS:
        logger = std_logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
        logger.setLevel(std_logging.WARNING)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.format_exc_info,
            redact_sensitive_values,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=False,
    )
