"""FastAPI application factory, routers and health endpoints."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

import structlog
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api.agent import router as agent_router
from app.api.auth import router as auth_router
from app.api.cart import router as cart_router
from app.api.eval import router as eval_router
from app.api.group_orders import router as group_orders_router
from app.api.orders import router as orders_router
from app.api.preferences import router as preferences_router
from app.api.profile import router as profile_router
from app.api.restaurants import router as restaurants_router
from app.api.suggest import router as suggest_router
from app.api.tokens import router as tokens_router
from app.config import Settings, get_settings
from app.db.session import Database
from app.dependencies import get_app_settings, get_database
from app.errors import error_response, register_exception_handlers
from app.llm.interface import GeminiProvider
from app.logging import configure_logging
from app.mcp.middleware import MCPGuardMiddleware
from app.mcp.server import create_mcp_route, create_mcp_server
from app.middleware import OriginCheckMiddleware, RequestContextMiddleware
from app.rate_limit import RateLimitMiddleware, SlidingWindowLimiter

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
        async with app.state.mcp_server.session_manager.run():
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
    application.state.mcp_rate_limiter = SlidingWindowLimiter()
    application.state.agent_rate_limiter = SlidingWindowLimiter()
    application.state.rest_rate_limiter = SlidingWindowLimiter()
    if resolved_settings.gemini_api_key is not None:
        application.state.llm_provider = GeminiProvider(
            api_key=resolved_settings.gemini_api_key.get_secret_value(),
            model=resolved_settings.gemini_model,
            max_retries=resolved_settings.agent_llm_max_retries,
            max_input_chars=resolved_settings.agent_max_input_chars,
            retry_base_seconds=resolved_settings.agent_llm_retry_base_seconds,
        )
    else:
        application.state.llm_provider = None
    mcp_server = create_mcp_server(
        resolved_settings,
        application.state.database,
        application.state.mcp_rate_limiter,
    )
    application.state.mcp_server = mcp_server
    mcp_route = create_mcp_route(mcp_server, resolved_settings)

    # Origin and MCP checks sit inside request logging so blocked requests are logged.
    application.add_middleware(RateLimitMiddleware, settings=resolved_settings)
    application.add_middleware(OriginCheckMiddleware, settings=resolved_settings)
    application.add_middleware(
        MCPGuardMiddleware,
        settings=resolved_settings,
        database=application.state.database,
    )
    application.add_middleware(RequestContextMiddleware)
    # Outermost: browser CORS uses only explicitly configured origins.
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved_settings.cors_origin_list),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Accept", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )
    register_exception_handlers(application)

    application.include_router(auth_router)
    application.include_router(agent_router)
    application.include_router(profile_router)
    application.include_router(eval_router)
    application.include_router(tokens_router)
    application.include_router(restaurants_router)
    application.include_router(cart_router)
    application.include_router(orders_router)
    application.include_router(group_orders_router)
    application.include_router(preferences_router)
    application.include_router(suggest_router)
    application.router.routes.append(mcp_route)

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
