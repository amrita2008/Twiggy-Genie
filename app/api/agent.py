"""Genie Agent REST API and SSE streaming endpoints."""

from __future__ import annotations

import json
import uuid
from typing import Any

import structlog
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent.conversation import (
    create_session,
    get_messages,
    get_session,
    list_sessions,
)
from app.agent.mcp_client import McpToolClient
from app.agent.orchestrator import AgentEvent, AgentOrchestrator
from app.auth.dependencies import CurrentAuth, extract_request_token
from app.db.session import Database
from app.dependencies import AppSettings, DbSession
from app.errors import AppError
from app.llm.interface import LLMProvider
from app.rate_limit import SlidingWindowLimiter

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["agent"])


class CreateConversationResponse(BaseModel):
    conversation_id: uuid.UUID = Field(description="Unique conversation identifier.")


class SendMessageRequest(BaseModel):
    message: str = Field(description="User message to send to the agent.")
    client_message_id: str | None = Field(
        default=None,
        max_length=128,
        description="Optional client-supplied id used to deduplicate retries.",
    )


class MessageResponse(BaseModel):
    message: str = Field(description="Final assistant response.")
    conversation_id: uuid.UUID = Field(description="Conversation identifier.")
    requires_approval: bool = Field(
        default=False,
        description="True when an order preview waits for explicit user approval.",
    )
    confirmation_id: uuid.UUID | None = Field(
        default=None,
        description="Confirmation id for a pending order approval, when present.",
    )


class ConversationHistoryResponse(BaseModel):
    messages: list[dict[str, Any]] = Field(description="List of conversation messages.")


def _provider(request: Request) -> LLMProvider:
    provider: LLMProvider | None = getattr(request.app.state, "llm_provider", None)
    if provider is None:
        raise AppError(
            "LLM_NOT_CONFIGURED",
            "The assistant provider is not configured",
            status_code=503,
        )
    return provider


def _enforce_rate_limit(request: Request, user_id: uuid.UUID, settings: AppSettings) -> None:
    limiter: SlidingWindowLimiter | None = getattr(request.app.state, "agent_rate_limiter", None)
    if limiter is None:
        return
    allowed, retry_after = limiter.allow(str(user_id), limit=settings.rate_limit_chat_per_min)
    if not allowed:
        raise AppError(
            "RATE_LIMITED",
            "Too many agent requests",
            status_code=429,
            details={"retry_after_seconds": retry_after},
            headers={"Retry-After": str(retry_after)},
        )


def _orchestrator(
    request: Request,
    *,
    provider: LLMProvider,
    database: Database,
    settings: AppSettings,
) -> AgentOrchestrator:
    return AgentOrchestrator(
        llm=provider,
        database=database,
        settings=settings,
        mcp_client=McpToolClient(request.app, timeout_seconds=settings.agent_tool_timeout_seconds),
    )


async def _require_owned_conversation(
    session: DbSession, conversation_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    owned = await get_session(session, conversation_id, user_id)
    if owned is None:
        raise AppError("NOT_FOUND", "Conversation not found", status_code=404)


@router.post(
    "/api/agent/conversations",
    response_model=CreateConversationResponse,
)
async def create_conversation(
    session: DbSession,
    auth: CurrentAuth,
) -> CreateConversationResponse:
    """Create a new conversation for the authenticated user."""
    chat_session = await create_session(session, auth.user_id)
    return CreateConversationResponse(conversation_id=chat_session.id)


@router.get(
    "/api/agent/conversations",
    response_model=list[CreateConversationResponse],
)
async def list_conversations(
    session: DbSession,
    auth: CurrentAuth,
) -> list[CreateConversationResponse]:
    """List all conversations for the authenticated user."""
    sessions = await list_sessions(session, auth.user_id)
    return [CreateConversationResponse(conversation_id=s.id) for s in sessions]


@router.get("/api/agent/conversations/{conversation_id}/history")
async def get_conversation_history(
    conversation_id: uuid.UUID,
    session: DbSession,
    auth: CurrentAuth,
) -> ConversationHistoryResponse:
    """Retrieve conversation history (user-isolated)."""
    await _require_owned_conversation(session, conversation_id, auth.user_id)
    msgs = await get_messages(session, conversation_id)
    return ConversationHistoryResponse(
        messages=[
            {
                "role": m.role,
                "content": m.content,
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs
        ]
    )


@router.post("/api/agent/conversations/{conversation_id}/messages")
async def send_message(
    conversation_id: uuid.UUID,
    request_body: SendMessageRequest,
    request: Request,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> MessageResponse:
    """Send a message and return the final assistant response."""
    provider = _provider(request)
    _enforce_rate_limit(request, auth.user_id, settings)
    await _require_owned_conversation(session, conversation_id, auth.user_id)
    if len(request_body.message) > settings.agent_max_input_chars:
        raise AppError("INVALID_INPUT", "Message is too long", status_code=400)
    database: Database = request.app.state.database
    token = extract_request_token(request)
    orchestrator = _orchestrator(request, provider=provider, database=database, settings=settings)

    final_text = ""
    requires_approval = False
    confirmation_id: uuid.UUID | None = None
    async for event in orchestrator.stream(
        user_id=auth.user_id,
        conversation_id=conversation_id,
        user_token=token,
        user_message=request_body.message,
        client_message_id=request_body.client_message_id,
    ):
        if event.event == "approval_required":
            requires_approval = True
            raw_confirmation = event.data.get("confirmation_id")
            try:
                confirmation_id = uuid.UUID(str(raw_confirmation))
            except (ValueError, TypeError):
                confirmation_id = None
        elif event.event == "message_complete":
            final_text = str(event.data.get("text", ""))
            if event.data.get("requires_approval"):
                requires_approval = True
        elif event.event == "error":
            code = str(event.data.get("code", "INTERNAL"))
            message = str(event.data.get("message", "Request failed"))
            raise AppError(code, message, status_code=_error_status(code))

    return MessageResponse(
        message=final_text,
        conversation_id=conversation_id,
        requires_approval=requires_approval,
        confirmation_id=confirmation_id,
    )


def _error_status(code: str) -> int:
    if code in {"NOT_FOUND"}:
        return 404
    if code in {"DUPLICATE_MESSAGE", "MAX_AGENT_STEPS", "REPEATED_TOOL_CALL"}:
        return 409
    if code.startswith("LLM_") or code.startswith("MCP_"):
        return 503
    return 400


@router.post("/api/agent/conversations/{conversation_id}/stream")
async def stream_conversation(
    conversation_id: uuid.UUID,
    request_body: SendMessageRequest,
    request: Request,
    session: DbSession,
    auth: CurrentAuth,
    settings: AppSettings,
) -> StreamingResponse:
    """Stream agent responses through SSE."""
    provider = _provider(request)
    _enforce_rate_limit(request, auth.user_id, settings)
    await _require_owned_conversation(session, conversation_id, auth.user_id)
    if len(request_body.message) > settings.agent_max_input_chars:
        raise AppError("INVALID_INPUT", "Message is too long", status_code=400)
    database: Database = request.app.state.database
    token = extract_request_token(request)
    orchestrator = _orchestrator(request, provider=provider, database=database, settings=settings)

    async def event_generator() -> Any:
        try:
            async for event in orchestrator.stream(
                user_id=auth.user_id,
                conversation_id=conversation_id,
                user_token=token,
                user_message=request_body.message,
                client_message_id=request_body.client_message_id,
            ):
                if await request.is_disconnected():
                    break
                yield _format_event(event)
        except GeneratorExit:
            raise
        except Exception:
            logger.exception("agent_sse_failed", conversation_id=str(conversation_id))
            yield _format_event(
                AgentEvent(
                    "error",
                    {"code": "INTERNAL", "message": "Internal server error"},
                )
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _format_event(event: AgentEvent) -> str:
    payload = {
        "event": event.event,
        "event_id": event.event_id,
        "data": event.data,
    }
    return f"id: {event.event_id}\ndata: {json.dumps(payload, default=str)}\n\n"
