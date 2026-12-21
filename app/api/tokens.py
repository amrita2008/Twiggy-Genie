"""Personal MCP token create and revoke endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.api.schemas import McpTokenResponse, StatusResponse
from app.auth import service as auth_service
from app.auth.dependencies import CurrentAuth
from app.dependencies import AppSettings, DbSession

router = APIRouter(tags=["tokens"])


@router.post("/api/tokens/mcp", response_model=McpTokenResponse)
async def create_mcp_token(
    session: DbSession, auth: CurrentAuth, settings: AppSettings
) -> McpTokenResponse:
    issued = await auth_service.issue_mcp_token(session, settings, user_id=auth.user_id)
    return McpTokenResponse(id=issued.token_id, token=issued.token, expires_at=issued.expires_at)


@router.delete("/api/tokens/mcp/{token_id}", response_model=StatusResponse)
async def revoke_mcp_token(
    token_id: uuid.UUID, session: DbSession, auth: CurrentAuth
) -> StatusResponse:
    await auth_service.revoke_mcp_token(session, user_id=auth.user_id, token_id=token_id)
    return StatusResponse(status="revoked")
