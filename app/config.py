"""Environment-based application configuration with fail-fast validation."""

from __future__ import annotations

import re
from enum import StrEnum
from functools import lru_cache
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from app.db.url import normalize_asyncpg_url

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

_HOSTNAME_PATTERN = re.compile(
    r"^(?=.{1,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))*$"
)
_PLACEHOLDER_PASSWORDS = frozenset({"", "change-me", "changeme", "password", "postgres", "twiggy"})
_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


class AppEnv(StrEnum):
    dev = "dev"
    prod = "prod"


class Settings(BaseSettings):
    """Typed application settings.

    Values come from environment variables and an optional local ``.env`` file.
    Validation errors never echo input values, so secrets in a bad value do not
    appear in error messages or logs.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
        populate_by_name=True,
    )

    # Required
    app_env: AppEnv
    database_url: SecretStr

    # Deployment
    domain: str | None = None
    log_level: LogLevel = "INFO"
    db_connect_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    # Comma-separated browser origins allowed for cross-origin REST requests.
    # Never a wildcard. MCP keeps its separate DOMAIN-based Origin check.
    cors_origins: str = ""
    # Use "none" only in production with HTTPS (cross-site frontend on Vercel).
    cookie_samesite: Literal["lax", "none"] = "lax"

    # LLM (server-side only). GEMINI_MODEL wins; legacy LLM_MODEL is accepted.
    gemini_api_key: SecretStr | None = None
    gemini_model: str = Field(
        default="gemini-3.5-flash-lite",
        validation_alias=AliasChoices("GEMINI_MODEL", "LLM_MODEL"),
    )

    # Lifetimes, limits and business thresholds
    session_ttl_hours: int = Field(default=168, ge=1, le=8760)
    eval_token_ttl_hours: int = Field(default=24, ge=1, le=8760)
    eval_token_enabled: bool = False
    # When enabled, all order-placement paths are blocked (evaluation/sandbox mode).
    evaluation_mode: bool = False
    sim_speed: float = Field(default=20.0, gt=0, le=10000)
    high_value_threshold_inr: int = Field(default=2000, ge=1)
    confirmation_ttl_min: int = Field(default=5, ge=1, le=60)
    group_invite_ttl_hours: int = Field(default=168, ge=1, le=720)
    max_agent_steps: int = Field(default=8, ge=1, le=50)
    agent_max_output_tokens: int = Field(default=1024, ge=1, le=8192)
    agent_temperature: float = Field(default=0.2, ge=0.0, le=1.0)
    agent_max_input_chars: int = Field(default=12000, ge=1000, le=200000)
    agent_max_tool_result_chars: int = Field(default=6000, ge=500, le=50000)
    agent_llm_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    agent_tool_timeout_seconds: float = Field(default=15.0, gt=0, le=120)
    agent_llm_max_retries: int = Field(default=2, ge=0, le=5)
    agent_llm_retry_base_seconds: float = Field(default=0.25, ge=0.0, le=30.0)

    # Rate limits (requests per minute)
    rate_limit_login_per_min: int = Field(default=10, ge=1)
    rate_limit_eval_token_per_min: int = Field(default=30, ge=1)
    rate_limit_rest_per_min: int = Field(default=120, ge=1)
    rate_limit_mcp_per_min: int = Field(default=120, ge=1)
    rate_limit_chat_per_min: int = Field(default=20, ge=1)
    rate_limit_password_reset_per_min: int = Field(default=5, ge=1)

    # Password reset lifetime and optional SMTP email delivery
    password_reset_ttl_min: int = Field(default=15, ge=1, le=120)
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from_email: str | None = None
    smtp_from_name: str = "Twiggy Genie"
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False

    # Optional notifications
    n8n_webhook_url: SecretStr | None = None
    n8n_webhook_secret: SecretStr | None = None

    @field_validator("database_url", mode="before")
    @classmethod
    def _validate_database_url(cls, value: object) -> str:
        if isinstance(value, SecretStr):
            raw = value.get_secret_value()
        elif isinstance(value, str):
            raw = value
        else:
            raise ValueError("DATABASE_URL must be a string")

        raw = raw.strip()
        if not raw:
            raise ValueError("DATABASE_URL must not be empty")

        try:
            url = make_url(raw)
        except ArgumentError as exc:
            raise ValueError("DATABASE_URL is not a valid database URL") from exc

        if url.drivername != "postgresql+asyncpg":
            raise ValueError("DATABASE_URL must use the postgresql+asyncpg:// scheme")
        if not url.host:
            raise ValueError("DATABASE_URL must include a host")
        if url.port is not None and not 1 <= url.port <= 65535:
            raise ValueError("DATABASE_URL must use a valid port between 1 and 65535")
        if not url.database:
            raise ValueError("DATABASE_URL must include a database name")
        return raw

    @field_validator(
        "domain",
        "gemini_api_key",
        "n8n_webhook_url",
        "n8n_webhook_secret",
        "smtp_host",
        "smtp_username",
        "smtp_password",
        "smtp_from_email",
        mode="before",
    )
    @classmethod
    def _empty_string_to_none(cls, value: object) -> object:
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator("domain")
    @classmethod
    def _normalize_domain(cls, value: str | None) -> str | None:
        if value is None:
            return None
        host = value.strip().rstrip(".").lower()
        if not _HOSTNAME_PATTERN.fullmatch(host):
            raise ValueError("DOMAIN must be a bare hostname without a scheme, port or path")
        return host

    @field_validator("n8n_webhook_url")
    @classmethod
    def _validate_webhook_url(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        raw = value.get_secret_value().strip()
        if not raw.lower().startswith(("http://", "https://")):
            raise ValueError("N8N_WEBHOOK_URL must start with http:// or https://")
        return SecretStr(raw)

    @field_validator("gemini_model")
    @classmethod
    def _validate_gemini_model(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("GEMINI_MODEL must not be empty")
        if stripped == "gemini-2.5-flash":
            raise ValueError(
                "gemini-2.5-flash is deprecated; use gemini-3.5-flash-lite in GEMINI_MODEL"
            )
        return stripped

    @field_validator("cors_origins")
    @classmethod
    def _normalize_cors_origins(cls, value: str) -> str:
        origins: list[str] = []
        for raw in value.split(","):
            item = raw.strip()
            if not item:
                continue
            if item == "*":
                raise ValueError("CORS_ORIGINS must not use a wildcard origin")
            try:
                parsed = urlsplit(item)
                port = parsed.port
            except ValueError as exc:
                raise ValueError("CORS_ORIGINS contains an invalid origin") from exc
            scheme = parsed.scheme.lower()
            host = (parsed.hostname or "").lower()
            if scheme not in {"http", "https"} or not host:
                raise ValueError("CORS_ORIGINS entries must be full http(s) origins")
            if parsed.username or parsed.password:
                raise ValueError("CORS_ORIGINS entries must not include credentials")
            if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
                raise ValueError("CORS_ORIGINS entries must not include a path, query or fragment")
            origin = f"{scheme}://{host}" + (f":{port}" if port is not None else "")
            if origin not in origins:
                origins.append(origin)
        return ",".join(origins)

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @model_validator(mode="after")
    def _validate_production_settings(self) -> Self:
        if self.cookie_samesite == "none" and self.app_env is not AppEnv.prod:
            raise ValueError("COOKIE_SAMESITE=none requires APP_ENV=prod with HTTPS")
        if self.app_env is not AppEnv.prod:
            return self

        for origin in self.cors_origin_list:
            parsed = urlsplit(origin)
            host = (parsed.hostname or "").lower()
            if parsed.scheme != "https" or host in _LOOPBACK_HOSTS:
                raise ValueError("CORS_ORIGINS must use public https origins when APP_ENV=prod")

        if self.domain is None:
            raise ValueError("DOMAIN is required when APP_ENV=prod")
        if self.domain in _LOOPBACK_HOSTS:
            raise ValueError("DOMAIN must be a public hostname when APP_ENV=prod")
        if self.gemini_api_key is None:
            raise ValueError("GEMINI_API_KEY is required when APP_ENV=prod")
        if self.smtp_host is not None and not (self.smtp_use_tls or self.smtp_use_ssl):
            raise ValueError(
                "SMTP_USE_TLS or SMTP_USE_SSL must be enabled when SMTP is configured in production"
            )

        url = make_url(self.database_url.get_secret_value())
        password = url.password or ""
        if password.lower() in _PLACEHOLDER_PASSWORDS:
            raise ValueError("DATABASE_URL must use a non-placeholder password when APP_ENV=prod")
        return self

    @property
    def sqlalchemy_database_url(self) -> str:
        """Return the normalized database URL for SQLAlchemy. Never log this value."""
        return normalize_asyncpg_url(self.database_url.get_secret_value())

    @property
    def cors_origin_list(self) -> tuple[str, ...]:
        """Return the configured browser origins as a tuple."""
        return tuple(origin for origin in self.cors_origins.split(",") if origin)

    @property
    def frontend_base_url(self) -> str:
        """Return the public frontend origin used for invitation links."""
        origins = self.cors_origin_list
        return origins[0] if origins else "http://localhost:5173"

    @property
    def is_prod(self) -> bool:
        return self.app_env is AppEnv.prod


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load and cache settings. Raises ValidationError on missing or invalid config."""
    return Settings()  # type: ignore[call-arg]
