from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr, ValidationError

from app.config import AppEnv, Settings, get_settings

VALID_URL = "postgresql+asyncpg://twiggy:test-password@127.0.0.1:5432/twiggy_test"


def _make_settings(**values: Any) -> Settings:
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


def _make_settings_from_file(env_file: Path) -> Settings:
    return Settings(_env_file=env_file)  # type: ignore[call-arg]


STRONG_PROD_URL = "postgresql+asyncpg://twiggy:a-strong-prod-password@db:5432/twiggy"
PROD_BASE: dict[str, Any] = {
    "app_env": "prod",
    "domain": "twiggy.example.com",
    "gemini_api_key": "prod-gemini-key",
    "database_url": STRONG_PROD_URL,
}


def test_minimal_dev_settings_defaults(settings: Settings) -> None:
    assert settings.app_env is AppEnv.dev
    assert settings.is_prod is False
    assert settings.database_url.get_secret_value() == VALID_URL
    assert isinstance(settings.database_url, SecretStr)
    assert settings.domain is None
    assert settings.gemini_api_key is None
    assert settings.n8n_webhook_url is None
    assert settings.eval_token_enabled is False
    assert settings.log_level == "INFO"
    assert settings.sim_speed == 20.0
    assert settings.high_value_threshold_inr == 2000
    assert settings.confirmation_ttl_min == 5
    assert settings.max_agent_steps == 8
    assert settings.db_connect_timeout_seconds == 5.0
    assert settings.gemini_model == "gemini-3.5-flash-lite"
    assert settings.cors_origin_list == ()
    assert settings.cookie_samesite == "lax"


def test_settings_read_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DATABASE_URL", VALID_URL)
    monkeypatch.setenv("EVAL_TOKEN_ENABLED", "true")
    monkeypatch.setenv("SIM_SPEED", "5")
    monkeypatch.setenv("MAX_AGENT_STEPS", "12")
    monkeypatch.setenv("RATE_LIMIT_REST_PER_MIN", "60")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("DOMAIN", "twiggy.example.com")
    monkeypatch.setenv("UNKNOWN_SETTING", "ignored")

    loaded = _make_settings()

    assert loaded.app_env is AppEnv.dev
    assert loaded.eval_token_enabled is True
    assert loaded.sim_speed == 5.0
    assert loaded.max_agent_steps == 12
    assert loaded.rate_limit_rest_per_min == 60
    assert loaded.log_level == "DEBUG"
    assert loaded.domain == "twiggy.example.com"


def test_settings_read_from_dotenv_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        f"APP_ENV=dev\nDATABASE_URL={VALID_URL}\nEVAL_TOKEN_TTL_HOURS=48\nMAX_AGENT_STEPS=10\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("EVAL_TOKEN_TTL_HOURS", raising=False)
    monkeypatch.delenv("MAX_AGENT_STEPS", raising=False)

    loaded = _make_settings_from_file(env_file)

    assert loaded.app_env is AppEnv.dev
    assert loaded.eval_token_ttl_hours == 48
    assert loaded.max_agent_steps == 10


def test_environment_overrides_dotenv_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "APP_ENV=dev\n"
        "DATABASE_URL=postgresql+asyncpg://twiggy:from-file@filehost:5432/file_db\n"
        "MAX_AGENT_STEPS=4\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("MAX_AGENT_STEPS", "9")

    loaded = _make_settings_from_file(env_file)

    assert loaded.max_agent_steps == 9
    assert loaded.database_url.get_secret_value().endswith("/file_db")


def test_missing_app_env_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_ENV", raising=False)
    with pytest.raises(ValidationError) as exc_info:
        _make_settings(database_url=VALID_URL)
    assert "app_env" in str(exc_info.value)


def test_missing_database_url_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError) as exc_info:
        _make_settings(app_env="dev")
    assert "database_url" in str(exc_info.value)


def test_gemini_model_env_override_and_legacy_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    default = _make_settings(app_env="dev", database_url=VALID_URL)
    assert default.gemini_model == "gemini-3.5-flash-lite"

    monkeypatch.setenv("GEMINI_MODEL", "gemini-test-override")
    overridden = _make_settings(app_env="dev", database_url=VALID_URL)
    assert overridden.gemini_model == "gemini-test-override"

    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.setenv("LLM_MODEL", "gemini-legacy-value")
    legacy = _make_settings(app_env="dev", database_url=VALID_URL)
    assert legacy.gemini_model == "gemini-legacy-value"

    monkeypatch.setenv("GEMINI_MODEL", "gemini-preferred")
    preferred = _make_settings(app_env="dev", database_url=VALID_URL)
    assert preferred.gemini_model == "gemini-preferred"


def test_neon_database_url_is_normalized_for_asyncpg(
    settings_factory: Callable[..., Settings],
) -> None:
    settings = settings_factory(
        database_url=(
            "postgresql+asyncpg://twiggy:test-password@ep-demo.neon.tech/neondb"
            "?sslmode=require&channel_binding=require"
        )
    )
    normalized = settings.sqlalchemy_database_url
    assert "ssl=require" in normalized
    assert "sslmode" not in normalized
    assert "channel_binding" not in normalized
    assert "test-password" in normalized
    assert "test-password" not in repr(settings)


def test_cors_origins_are_normalized_and_validated(
    settings_factory: Callable[..., Settings],
) -> None:
    settings = settings_factory(
        cors_origins="https://App.Example.com/, https://app.example.com, https://other.example.com"
    )
    assert settings.cors_origin_list == ("https://app.example.com", "https://other.example.com")
    for bad in (
        "*",
        "https://user:pass@app.example.com",
        "https://app.example.com/path",
        "app.example.com",
        "ftp://app.example.com",
    ):
        with pytest.raises(ValidationError):
            settings_factory(cors_origins=bad)


def test_production_cors_and_cookie_constraints(
    settings_factory: Callable[..., Settings],
) -> None:
    with pytest.raises(ValidationError):
        settings_factory(cookie_samesite="none")
    with pytest.raises(ValidationError):
        settings_factory(
            **PROD_BASE,
            cors_origins="http://app.example.com",
        )
    settings = settings_factory(
        **PROD_BASE,
        cors_origins="https://app.example.com",
        cookie_samesite="none",
    )
    assert settings.cors_origin_list == ("https://app.example.com",)
    assert settings.cookie_samesite == "none"


def test_invalid_app_env_fails(settings_factory: Callable[..., Settings]) -> None:
    with pytest.raises(ValidationError) as exc_info:
        settings_factory(app_env="staging")
    assert "app_env" in str(exc_info.value)


@pytest.mark.parametrize(
    ("url", "expected_fragment"),
    [
        ("mysql+asyncpg://twiggy:s3cr3t@localhost:3306/twiggy", "postgresql+asyncpg://"),
        ("postgresql://twiggy:s3cr3t@localhost:5432/twiggy", "postgresql+asyncpg://"),
        ("postgresql+psycopg://twiggy:s3cr3t@localhost:5432/twiggy", "postgresql+asyncpg://"),
        ("sqlite+aiosqlite:///./test.db", "postgresql+asyncpg://"),
        ("postgresql+asyncpg://twiggy:s3cr3t@/twiggy", "host"),
        ("postgresql+asyncpg://twiggy:s3cr3t@localhost:5432/", "database name"),
        ("postgresql+asyncpg://twiggy:s3cr3t@localhost:99999/twiggy", "valid port"),
        ("postgresql+asyncpg://twiggy:s3cr3t@localhost:0/twiggy", "valid port"),
        ("not a database url s3cr3t", "valid database URL"),
        ("   ", "must not be empty"),
        ("", "must not be empty"),
        (None, "must be a string"),
        (12345, "must be a string"),
    ],
)
def test_invalid_database_urls_are_rejected_without_leaking_values(
    settings_factory: Callable[..., Settings],
    url: object,
    expected_fragment: str,
) -> None:
    with pytest.raises(ValidationError) as exc_info:
        settings_factory(database_url=url)
    message = str(exc_info.value)
    assert expected_fragment in message
    assert "s3cr3t" not in message


def test_database_url_is_trimmed(settings_factory: Callable[..., Settings]) -> None:
    settings = settings_factory(database_url=f"  {VALID_URL}  ")
    assert settings.database_url.get_secret_value() == VALID_URL


@pytest.mark.parametrize(
    ("overrides", "expected_fragment"),
    [
        (
            {"app_env": "prod", "gemini_api_key": "prod-key", "database_url": STRONG_PROD_URL},
            "DOMAIN is required",
        ),
        (
            {**PROD_BASE, "domain": "localhost"},
            "public hostname",
        ),
        (
            {**PROD_BASE, "domain": "127.0.0.1"},
            "public hostname",
        ),
        (
            {k: v for k, v in PROD_BASE.items() if k != "gemini_api_key"},
            "GEMINI_API_KEY is required",
        ),
        (
            {**PROD_BASE, "database_url": "postgresql+asyncpg://twiggy:change-me@db:5432/twiggy"},
            "non-placeholder password",
        ),
        (
            {**PROD_BASE, "database_url": "postgresql+asyncpg://twiggy@db:5432/twiggy"},
            "non-placeholder password",
        ),
    ],
)
def test_production_settings_require_safe_values(
    settings_factory: Callable[..., Settings],
    overrides: dict[str, Any],
    expected_fragment: str,
) -> None:
    with pytest.raises(ValidationError) as exc_info:
        settings_factory(**overrides)
    assert expected_fragment in str(exc_info.value)


def test_valid_production_settings(settings_factory: Callable[..., Settings]) -> None:
    settings = settings_factory(**PROD_BASE)
    assert settings.is_prod is True
    assert settings.domain == "twiggy.example.com"
    assert settings.gemini_api_key is not None
    assert settings.gemini_api_key.get_secret_value() == "prod-gemini-key"


@pytest.mark.parametrize(
    "domain",
    [
        "https://twiggy.example.com",
        "twiggy.example.com/path",
        "twiggy.example.com:8080",
        "bad host",
        "-bad.example.com",
        "bad-.example.com",
        "twiggy..example.com",
        "a" * 64 + ".example.com",
    ],
)
def test_invalid_domain_formats_are_rejected(
    settings_factory: Callable[..., Settings], domain: str
) -> None:
    with pytest.raises(ValidationError) as exc_info:
        settings_factory(
            domain=domain, app_env="prod", gemini_api_key="k", database_url=STRONG_PROD_URL
        )
    assert "DOMAIN" in str(exc_info.value)


def test_domain_is_normalized(settings_factory: Callable[..., Settings]) -> None:
    settings = settings_factory(domain="  Twiggy.Example.COM. ")
    assert settings.domain == "twiggy.example.com"


@pytest.mark.parametrize(
    "overrides",
    [
        {"session_ttl_hours": 0},
        {"eval_token_ttl_hours": 0},
        {"sim_speed": 0},
        {"sim_speed": -1},
        {"high_value_threshold_inr": 0},
        {"confirmation_ttl_min": 0},
        {"confirmation_ttl_min": 61},
        {"max_agent_steps": 0},
        {"max_agent_steps": 51},
        {"rate_limit_login_per_min": 0},
        {"rate_limit_eval_token_per_min": 0},
        {"rate_limit_rest_per_min": -5},
        {"rate_limit_mcp_per_min": 0},
        {"rate_limit_chat_per_min": 0},
        {"db_connect_timeout_seconds": 0},
        {"db_connect_timeout_seconds": 61},
        {"log_level": "LOUD"},
        {"gemini_model": "   "},
        {"gemini_model": "gemini-2.5-flash"},
        {"n8n_webhook_url": "ftp://example.com/hook"},
        {"eval_token_enabled": "not-a-boolean"},
    ],
)
def test_invalid_settings_are_rejected(
    settings_factory: Callable[..., Settings], overrides: dict[str, Any]
) -> None:
    with pytest.raises(ValidationError):
        settings_factory(**overrides)


def test_optional_values_normalize_blank_to_none(
    settings_factory: Callable[..., Settings],
) -> None:
    settings = settings_factory(domain="  ", gemini_api_key="", n8n_webhook_url="   ")
    assert settings.domain is None
    assert settings.gemini_api_key is None
    assert settings.n8n_webhook_url is None


def test_secrets_are_hidden_from_repr_and_str(
    settings_factory: Callable[..., Settings],
) -> None:
    settings = settings_factory(
        database_url="postgresql+asyncpg://twiggy:topsecretpw@localhost:5432/twiggy",
        gemini_api_key="gem-secret-key",
        n8n_webhook_url="https://hooks.example.com/hook-secret",
    )
    rendered = f"{settings!r} {settings!s}"
    assert "topsecretpw" not in rendered
    assert "gem-secret-key" not in rendered
    assert "hook-secret" not in rendered
    assert str(settings.database_url) == "**********"
    assert settings.sqlalchemy_database_url.endswith("@localhost:5432/twiggy")


def test_get_settings_fails_fast_without_required_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        get_settings()


def test_get_settings_is_cached(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DATABASE_URL", VALID_URL)
    first = get_settings()
    second = get_settings()
    assert first is second
