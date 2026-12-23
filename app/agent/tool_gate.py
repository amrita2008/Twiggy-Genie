"""Deterministic Tool Gate between the LLM and MCP execution.

The LLM never has unilateral authority to execute sensitive operations.
Approval state is durable (``agent_approvals``) and bound to the authenticated
user, conversation, exact confirmation ID, expiry, and high-value state.
The Gate is enforced in trusted backend code for every tool call.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.tools import ALLOWED_TOOLS
from app.db.models import AgentApproval, Confirmation


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


@dataclass(frozen=True)
class ApprovalSnapshot:
    """Immutable view of one approval row for deterministic evaluation."""

    id: uuid.UUID
    user_id: uuid.UUID
    session_id: uuid.UUID
    confirmation_id: uuid.UUID
    requires_high_value_ack: bool
    approved_at: datetime | None
    high_value_acked_at: datetime | None
    consumed_at: datetime | None
    expires_at: datetime


@dataclass(frozen=True)
class ConfirmationSnapshot:
    """Authoritative confirmation fields needed by the Gate."""

    id: uuid.UUID
    user_id: uuid.UUID
    used_at: datetime | None
    expires_at: datetime
    requires_high_value_ack: bool


@dataclass(frozen=True)
class ToolGateDecision:
    """Result of a Tool Gate evaluation."""

    allowed: bool
    reason: str | None = None
    approval_id: uuid.UUID | None = None
    acknowledge_high_value: bool = False


def evaluate_place_order(
    *,
    requested_confirmation_id: str | uuid.UUID,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    approval: ApprovalSnapshot | None,
    other_approval_exists: bool,
    confirmation: ConfirmationSnapshot | None,
    now: datetime | None = None,
) -> ToolGateDecision:
    """Pure deterministic decision for ``place_order``."""
    current = _utc(now or datetime.now(UTC))

    try:
        confirmation_id = uuid.UUID(str(requested_confirmation_id))
    except (ValueError, AttributeError, TypeError):
        return ToolGateDecision(False, "CONFIRMATION_NOT_FOUND")

    if approval is None:
        if other_approval_exists:
            return ToolGateDecision(False, "APPROVAL_CONFIRMATION_MISMATCH")
        return ToolGateDecision(False, "PLACE_ORDER_REQUIRES_APPROVAL")

    if (
        approval.user_id != user_id
        or approval.session_id != session_id
        or approval.confirmation_id != confirmation_id
    ):
        return ToolGateDecision(False, "APPROVAL_CONFIRMATION_MISMATCH")

    if approval.consumed_at is not None:
        return ToolGateDecision(False, "CONFIRMATION_USED")
    if _utc(approval.expires_at) <= current:
        return ToolGateDecision(False, "CONFIRMATION_EXPIRED")
    if approval.approved_at is None:
        return ToolGateDecision(False, "PLACE_ORDER_REQUIRES_APPROVAL")
    if approval.requires_high_value_ack and approval.high_value_acked_at is None:
        return ToolGateDecision(False, "HIGH_VALUE_ACK_REQUIRED")

    if confirmation is None:
        return ToolGateDecision(False, "CONFIRMATION_NOT_FOUND")
    if confirmation.user_id != user_id or confirmation.id != confirmation_id:
        return ToolGateDecision(False, "CONFIRMATION_NOT_FOUND")
    if confirmation.used_at is not None:
        return ToolGateDecision(False, "CONFIRMATION_USED")
    if _utc(confirmation.expires_at) <= current:
        return ToolGateDecision(False, "CONFIRMATION_EXPIRED")

    requires_ack = confirmation.requires_high_value_ack or approval.requires_high_value_ack
    if requires_ack and approval.high_value_acked_at is None:
        return ToolGateDecision(False, "HIGH_VALUE_ACK_REQUIRED")

    return ToolGateDecision(
        True,
        approval_id=approval.id,
        acknowledge_high_value=requires_ack,
    )


class ToolGate:
    """Database-backed Tool Gate applied to every model-requested tool call."""

    async def evaluate(
        self,
        session: AsyncSession,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        user_id: uuid.UUID,
        session_id: uuid.UUID,
        explicit_cancel_intent: bool = False,
        now: datetime | None = None,
    ) -> ToolGateDecision:
        if tool_name not in ALLOWED_TOOLS:
            return ToolGateDecision(False, f"UNKNOWN_TOOL:{tool_name}")

        if tool_name == "place_order":
            raw_confirmation = arguments.get("confirmation_id")
            try:
                confirmation_id = uuid.UUID(str(raw_confirmation))
            except (ValueError, AttributeError, TypeError):
                return ToolGateDecision(False, "CONFIRMATION_NOT_FOUND")

            approval_row = await session.scalar(
                select(AgentApproval).where(
                    AgentApproval.user_id == user_id,
                    AgentApproval.session_id == session_id,
                    AgentApproval.confirmation_id == confirmation_id,
                )
            )
            other_row = await session.scalar(
                select(AgentApproval.id).where(
                    AgentApproval.user_id == user_id,
                    AgentApproval.session_id == session_id,
                )
            )
            confirmation_row = await session.scalar(
                select(Confirmation).where(
                    Confirmation.id == confirmation_id,
                    Confirmation.user_id == user_id,
                )
            )
            approval = _snapshot(approval_row)
            confirmation = (
                ConfirmationSnapshot(
                    id=confirmation_row.id,
                    user_id=confirmation_row.user_id,
                    used_at=confirmation_row.used_at,
                    expires_at=_utc(confirmation_row.expires_at),
                    requires_high_value_ack=confirmation_row.requires_high_value_ack,
                )
                if confirmation_row is not None
                else None
            )
            return evaluate_place_order(
                requested_confirmation_id=confirmation_id,
                user_id=user_id,
                session_id=session_id,
                approval=approval,
                other_approval_exists=other_row is not None,
                confirmation=confirmation,
                now=now,
            )

        if tool_name == "cancel_order":
            if not explicit_cancel_intent:
                return ToolGateDecision(False, "CANCEL_ORDER_REQUIRES_EXPLICIT_INTENT")
            return ToolGateDecision(True)

        return ToolGateDecision(True)


def _snapshot(row: AgentApproval | None) -> ApprovalSnapshot | None:
    if row is None:
        return None
    return ApprovalSnapshot(
        id=row.id,
        user_id=row.user_id,
        session_id=row.session_id,
        confirmation_id=row.confirmation_id,
        requires_high_value_ack=row.requires_high_value_ack,
        approved_at=row.approved_at,
        high_value_acked_at=row.high_value_acked_at,
        consumed_at=row.consumed_at,
        expires_at=_utc(row.expires_at),
    )
