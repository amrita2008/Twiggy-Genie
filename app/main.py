"""FastAPI application factory, routers and health endpoints."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

import structlog
from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse

from app import __version__
from app.api.auth import router as auth_router
from app.api.eval import router as eval_router
from app.api.profile import router as profile_router
from app.api.tokens import router as tokens_router
from app.config import Settings, get_settings
from app.db.session import Database
from app.dependencies import get_app_settings, get_database
from app.errors import error_response, register_exception_handlers
from app.logging import configure_logging
from app.middleware import OriginCheckMiddleware, RequestContextMiddleware
from app.rate_limit import RateLimitMiddleware

__all__ = ["app", "create_app", "get_app_settings", "get_database"]

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    logger.info(
        "application_started",
        app_env=settings.app_env.value,
        version=__version__,
        log_level=settings.log_level,
    )
    try:
        yield
    finally:
        database: Database = app.state.database
        await database.dispose()
        logger.info("application_stopped", app_env=settings.app_env.value)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create the FastAPI application. Settings load and validate at startup."""
    resolved_settings = settings if settings is not None else get_settings()
    configure_logging(resolved_settings.log_level)

    application = FastAPI(
        title="Twiggy Genie",
        description="Twiggy Genie commerce API.",
        version=__version__,
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.database = Database(resolved_settings.sqlalchemy_database_url)

    # Origin checks sit inside request logging so blocked requests are logged.
    application.add_middleware(RateLimitMiddleware, settings=resolved_settings)
    application.add_middleware(OriginCheckMiddleware, settings=resolved_settings)
    application.add_middleware(RequestContextMiddleware)
    register_exception_handlers(application)

    application.include_router(auth_router)
    application.include_router(profile_router)
    application.include_router(eval_router)
    application.include_router(tokens_router)

    @application.get("/healthz", tags=["health"], summary="Liveness probe")
    async def healthz() -> dict[str, str]:
        # Liveness only: never touches the database.
        return {"status": "ok"}

    @application.get("/readyz", tags=["health"], summary="Readiness probe")
    async def readyz(
        database: Annotated[Database, Depends(get_database)],
        app_settings: Annotated[Settings, Depends(get_app_settings)],
    ) -> JSONResponse:
        try:
            await database.ping(app_settings.db_connect_timeout_seconds)
        except Exception as exc:
            # Readiness reports failure without leaking connection details.
            logger.warning("readiness_check_failed", error_type=type(exc).__name__)
            payload = error_response(
                "NOT_READY", "Service is not ready", {"database": "unavailable"}
            )
            return JSONResponse(status_code=503, content=payload)
        return JSONResponse(
            status_code=200,
            content={"status": "ready", "checks": {"database": "ok"}},
        )

    return application


app = create_app()
