"""Genie Agent REST API and SSE streaming endpoints."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

import structlog
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agent.approvals import get_latest_approval
from app.agent.conversation import (
    create_session,
    get_messages,
    get_session,
    list_sessions,
)
from app.agent.group_client import GroupToolClient
from app.agent.mcp_client import McpToolClient
from app.agent.orchestrator import AgentEvent, AgentOrchestrator
from app.auth.dependencies import CurrentAuth, extract_request_token
from app.db.models import Cart, Confirmation, Order
from app.db.session import Database
from app.dependencies import AppSettings, DbSession
from app.errors import AppError
from app.llm.interface import LLMProvider
from app.rate_limit import SlidingWindowLimiter
from app.services import orders as order_service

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


class ApprovalRestaurant(BaseModel):
    id: str
    name: str


class ApprovalItem(BaseModel):
    dish_id: str
    name: str
    qty: int
    unit_price_inr: int
    line_total_inr: int


class RecoveredApproval(BaseModel):
    status: Literal["pending", "expired", "stale", "used", "invalid"]
    stage: Literal["awaiting_approval", "awaiting_high_value_ack", "approved"] | None = None
    confirmation_id: uuid.UUID
    expires_at: datetime
    restaurant: ApprovalRestaurant | None = None
    items: list[ApprovalItem] = Field(default_factory=list)
    total_inr: int | None = None
    eta_min: int | None = None
    delivery_address: str | None = None
    summary: str | None = None
    warnings: list[str] = Field(default_factory=list)
    over_budget: bool = False
    amount_over_inr: int = 0
    budget_inr: int | None = None
    requires_high_value_ack: bool = False
    existing_order_id: uuid.UUID | None = None


class PendingApprovalResponse(BaseModel):
    approval: RecoveredApproval | None = None


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _approval_restaurant(snapshot: dict[str, Any]) -> ApprovalRestaurant | None:
    raw = snapshot.get("restaurant")
    if not isinstance(raw, dict):
        return None
    rest_id = raw.get("id")
    name = raw.get("name")
    if not isinstance(rest_id, str) or not isinstance(name, str):
        return None
    return ApprovalRestaurant(id=rest_id, name=name)


def _approval_items(snapshot: dict[str, Any]) -> list[ApprovalItem]:
    raw_items = snapshot.get("items")
    if not isinstance(raw_items, list):
        return []
    items: list[ApprovalItem] = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        try:
            items.append(
                ApprovalItem(
                    dish_id=str(raw["dish_id"]),
                    name=str(raw["name"]),
                    qty=int(raw["qty"]),
                    unit_price_inr=int(raw["unit_price_inr"]),
                    line_total_inr=int(raw["line_total_inr"]),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return items


@router.get(
    "/api/agent/conversations/{conversation_id}/pending-approval",
    response_model=PendingApprovalResponse,
)
async def get_pending_approval(
    conversation_id: uuid.UUID,
    session: DbSession,
    auth: CurrentAuth,
) -> PendingApprovalResponse:
    """Return the authoritative latest approval for an owned conversation, if any."""
    await _require_owned_conversation(session, conversation_id, auth.user_id)
    approval = await get_latest_approval(session, user_id=auth.user_id, session_id=conversation_id)
    if approval is None:
        return PendingApprovalResponse(approval=None)

    confirmation = await session.scalar(
        select(Confirmation).where(
            Confirmation.id == approval.confirmation_id,
            Confirmation.user_id == auth.user_id,
        )
    )
    requires_ack = approval.requires_high_value_ack
    expires_at = _utc(approval.expires_at)
    if confirmation is None:
        return PendingApprovalResponse(
            approval=RecoveredApproval(
                status="invalid",
                confirmation_id=approval.confirmation_id,
                expires_at=expires_at,
                requires_high_value_ack=requires_ack,
            )
        )

    requires_ack = requires_ack or confirmation.requires_high_value_ack
    confirmation_expiry = _utc(confirmation.expires_at)
    expires_at = min(expires_at, confirmation_expiry)
    snapshot = confirmation.snapshot if isinstance(confirmation.snapshot, dict) else {}
    restaurant = _approval_restaurant(snapshot)
    items = _approval_items(snapshot)
    base: dict[str, Any] = {
        "confirmation_id": confirmation.id,
        "expires_at": expires_at,
        "restaurant": restaurant,
        "items": items,
        "total_inr": int(confirmation.total_inr),
        "eta_min": int(confirmation.eta_min),
        "delivery_address": snapshot.get("delivery_address")
        if isinstance(snapshot.get("delivery_address"), str)
        else None,
        "summary": snapshot.get("summary") if isinstance(snapshot.get("summary"), str) else None,
        "warnings": [str(item) for item in snapshot.get("warnings", []) if isinstance(item, str)]
        if isinstance(snapshot.get("warnings"), list)
        else [],
        "over_budget": bool(snapshot.get("over_budget", False)),
        "amount_over_inr": int(snapshot.get("amount_over_inr", 0) or 0),
        "budget_inr": snapshot.get("budget") if isinstance(snapshot.get("budget"), int) else None,
        "requires_high_value_ack": requires_ack,
    }

    if approval.consumed_at is not None or confirmation.used_at is not None:
        existing_order_id = await session.scalar(
            select(Order.id).where(
                Order.confirmation_id == confirmation.id, Order.user_id == auth.user_id
            )
        )
        return PendingApprovalResponse(
            approval=RecoveredApproval(status="used", existing_order_id=existing_order_id, **base)
        )

    now = datetime.now(UTC)
    if expires_at <= now:
        return PendingApprovalResponse(approval=RecoveredApproval(status="expired", **base))

    cart = await session.scalar(select(Cart).where(Cart.user_id == auth.user_id))
    current_hash: str | None = None
    if cart is not None:
        lines = await order_service._load_cart_lines(session, cart.id)
        if lines:
            current_hash = order_service._cart_hash(auth.user_id, cart.restaurant_id, lines)
    if current_hash != confirmation.cart_hash:
        return PendingApprovalResponse(approval=RecoveredApproval(status="stale", **base))

    if approval.approved_at is None:
        stage: Literal["awaiting_approval", "awaiting_high_value_ack", "approved"] = (
            "awaiting_approval"
        )
    elif requires_ack and approval.high_value_acked_at is None:
        stage = "awaiting_high_value_ack"
    else:
        stage = "approved"
    return PendingApprovalResponse(
        approval=RecoveredApproval(status="pending", stage=stage, **base)
    )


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
        group_client=GroupToolClient(
            request.app, timeout_seconds=settings.agent_tool_timeout_seconds
        ),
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
