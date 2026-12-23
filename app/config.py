"""Environment-based application configuration with fail-fast validation."""

from __future__ import annotations

import re
from enum import StrEnum
from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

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
    )

    # Required
    app_env: AppEnv
    database_url: SecretStr

    # Deployment
    domain: str | None = None
    log_level: LogLevel = "INFO"
    db_connect_timeout_seconds: float = Field(default=5.0, gt=0, le=60)

    # LLM (server-side only)
    gemini_api_key: SecretStr | None = None
    llm_model: str = "gemini-2.5-flash"

    # Lifetimes, limits and business thresholds
    session_ttl_hours: int = Field(default=168, ge=1, le=8760)
    eval_token_ttl_hours: int = Field(default=24, ge=1, le=8760)
    eval_token_enabled: bool = False
    sim_speed: float = Field(default=20.0, gt=0, le=10000)
    high_value_threshold_inr: int = Field(default=2000, ge=1)
    confirmation_ttl_min: int = Field(default=5, ge=1, le=60)
    max_agent_steps: int = Field(default=8, ge=1, le=50)
    agent_max_output_tokens: int = Field(default=1024, ge=1, le=8192)
    agent_temperature: float = Field(default=0.2, ge=0.0, le=1.0)
    agent_max_input_chars: int = Field(default=12000, ge=1000, le=200000)
    agent_max_tool_result_chars: int = Field(default=6000, ge=500, le=50000)
    agent_llm_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    agent_tool_timeout_seconds: float = Field(default=15.0, gt=0, le=120)
    agent_llm_max_retries: int = Field(default=2, ge=0, le=5)

    # Rate limits (requests per minute)
    rate_limit_login_per_min: int = Field(default=10, ge=1)
    rate_limit_eval_token_per_min: int = Field(default=30, ge=1)
    rate_limit_rest_per_min: int = Field(default=120, ge=1)
    rate_limit_mcp_per_min: int = Field(default=120, ge=1)
    rate_limit_chat_per_min: int = Field(default=20, ge=1)

    # Optional notifications
    n8n_webhook_url: SecretStr | None = None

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

    @field_validator("domain", "gemini_api_key", "n8n_webhook_url", mode="before")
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

    @field_validator("llm_model")
    @classmethod
    def _validate_llm_model(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("LLM_MODEL must not be empty")
        return stripped

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @model_validator(mode="after")
    def _validate_production_settings(self) -> Self:
        if self.app_env is not AppEnv.prod:
            return self

        if self.domain is None:
            raise ValueError("DOMAIN is required when APP_ENV=prod")
        if self.domain in _LOOPBACK_HOSTS:
            raise ValueError("DOMAIN must be a public hostname when APP_ENV=prod")
        if self.gemini_api_key is None:
            raise ValueError("GEMINI_API_KEY is required when APP_ENV=prod")

        url = make_url(self.database_url.get_secret_value())
        password = url.password or ""
        if password.lower() in _PLACEHOLDER_PASSWORDS:
            raise ValueError("DATABASE_URL must use a non-placeholder password when APP_ENV=prod")
        return self

    @property
    def sqlalchemy_database_url(self) -> str:
        """Return the raw database URL for SQLAlchemy. Never log this value."""
        return self.database_url.get_secret_value()

    @property
    def is_prod(self) -> bool:
        return self.app_env is AppEnv.prod


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load and cache settings. Raises ValidationError on missing or invalid config."""
    return Settings()  # type: ignore[call-arg]
