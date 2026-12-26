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
from app.db.models import AgentApproval, Cart, CartItem, Confirmation, Dish, GroupOrderItem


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
    total_inr: int | None = None
    budget_inr: int | None = None
    budget_enforced: bool = False
    kind: str = "order"
    group_order_id: uuid.UUID | None = None


@dataclass(frozen=True)
class ToolGateDecision:
    """Result of a Tool Gate evaluation."""

    allowed: bool
    reason: str | None = None
    approval_id: uuid.UUID | None = None
    acknowledge_high_value: bool = False
    high_value_total_inr: int | None = None


def evaluate_place_order(
    *,
    requested_confirmation_id: str | uuid.UUID,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    approval: ApprovalSnapshot | None,
    other_approval_exists: bool,
    confirmation: ConfirmationSnapshot | None,
    stated_budget_inr: int | None = None,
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

    # A budget constraint from the conversation must match the preview that
    # created this confirmation. Any add/change/removal makes it stale.
    if stated_budget_inr is not None:
        if not confirmation.budget_enforced or confirmation.budget_inr != stated_budget_inr:
            return ToolGateDecision(False, "BUDGET_CHANGED")
    elif confirmation.budget_enforced:
        return ToolGateDecision(False, "BUDGET_CHANGED")
    if confirmation.budget_enforced:
        if confirmation.budget_inr is None or confirmation.budget_inr <= 0:
            return ToolGateDecision(False, "BUDGET_CHANGED")
        if confirmation.total_inr is not None and confirmation.total_inr > confirmation.budget_inr:
            return ToolGateDecision(False, "BUDGET_EXCEEDED")

    requires_ack = confirmation.requires_high_value_ack or approval.requires_high_value_ack
    if requires_ack and approval.high_value_acked_at is None:
        return ToolGateDecision(False, "HIGH_VALUE_ACK_REQUIRED")

    return ToolGateDecision(
        True,
        approval_id=approval.id,
        acknowledge_high_value=requires_ack,
    )


def evaluate_place_group_order(
    *,
    requested_group_id: str | uuid.UUID,
    requested_confirmation_id: str | uuid.UUID,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    approval: ApprovalSnapshot | None,
    other_approval_exists: bool,
    confirmation: ConfirmationSnapshot | None,
    stated_budget_inr: int | None = None,
    now: datetime | None = None,
) -> ToolGateDecision:
    """Pure deterministic decision for ``place_group_order``."""
    current = _utc(now or datetime.now(UTC))

    try:
        confirmation_id = uuid.UUID(str(requested_confirmation_id))
        group_id = uuid.UUID(str(requested_group_id))
    except (ValueError, AttributeError, TypeError):
        return ToolGateDecision(False, "CONFIRMATION_NOT_FOUND")

    if approval is None:
        if other_approval_exists:
            return ToolGateDecision(False, "APPROVAL_CONFIRMATION_MISMATCH")
        return ToolGateDecision(False, "PLACE_GROUP_ORDER_REQUIRES_APPROVAL")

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
        return ToolGateDecision(False, "PLACE_GROUP_ORDER_REQUIRES_APPROVAL")

    if confirmation is None:
        return ToolGateDecision(False, "CONFIRMATION_NOT_FOUND")
    if (
        confirmation.user_id != user_id
        or confirmation.id != confirmation_id
        or confirmation.kind != "group"
        or confirmation.group_order_id != group_id
    ):
        return ToolGateDecision(False, "CONFIRMATION_NOT_FOUND")
    if confirmation.used_at is not None:
        return ToolGateDecision(False, "CONFIRMATION_USED")
    if _utc(confirmation.expires_at) <= current:
        return ToolGateDecision(False, "CONFIRMATION_EXPIRED")

    requires_ack = confirmation.requires_high_value_ack or approval.requires_high_value_ack
    if requires_ack and approval.high_value_acked_at is None:
        return ToolGateDecision(False, "HIGH_VALUE_ACK_REQUIRED")

    if stated_budget_inr is not None:
        if not confirmation.budget_enforced or confirmation.budget_inr != stated_budget_inr:
            return ToolGateDecision(False, "BUDGET_CHANGED")
    elif confirmation.budget_enforced:
        return ToolGateDecision(False, "BUDGET_CHANGED")
    if confirmation.budget_enforced:
        if confirmation.budget_inr is None or confirmation.budget_inr <= 0:
            return ToolGateDecision(False, "BUDGET_CHANGED")
        if confirmation.total_inr is not None and confirmation.total_inr > confirmation.budget_inr:
            return ToolGateDecision(False, "BUDGET_EXCEEDED")

    return ToolGateDecision(
        True,
        approval_id=approval.id,
        acknowledge_high_value=requires_ack,
        high_value_total_inr=confirmation.total_inr if requires_ack else None,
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
        stated_budget_inr: int | None = None,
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
            confirmation = _confirmation_snapshot(confirmation_row)
            return evaluate_place_order(
                requested_confirmation_id=confirmation_id,
                user_id=user_id,
                session_id=session_id,
                approval=approval,
                other_approval_exists=other_row is not None,
                confirmation=confirmation,
                stated_budget_inr=stated_budget_inr,
                now=now,
            )

        if tool_name == "place_group_order":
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
            return evaluate_place_group_order(
                requested_group_id=str(arguments.get("group_order_id", "")),
                requested_confirmation_id=confirmation_id,
                user_id=user_id,
                session_id=session_id,
                approval=_snapshot(approval_row),
                other_approval_exists=other_row is not None,
                confirmation=_confirmation_snapshot(confirmation_row),
                stated_budget_inr=stated_budget_inr,
                now=now,
            )

        if tool_name == "cancel_order":
            if not explicit_cancel_intent:
                return ToolGateDecision(False, "CANCEL_ORDER_REQUIRES_EXPLICIT_INTENT")
            return ToolGateDecision(True)

        if stated_budget_inr is not None:
            if tool_name == "add_to_cart":
                projected = await _projected_cart_subtotal(session, user_id, arguments)
                if projected is not None and projected > stated_budget_inr:
                    return ToolGateDecision(False, "BUDGET_EXCEEDED")
            elif tool_name == "preview_order":
                subtotal = await _current_cart_subtotal(session, user_id)
                if subtotal > stated_budget_inr:
                    return ToolGateDecision(False, "BUDGET_EXCEEDED")
            elif tool_name == "preview_group_order":
                group_id = _parse_uuid(arguments.get("group_order_id"))
                if group_id is not None:
                    subtotal = await _current_group_subtotal(session, group_id)
                    if subtotal > stated_budget_inr:
                        return ToolGateDecision(False, "BUDGET_EXCEEDED")
            elif tool_name == "add_group_order_item":
                group_id = _parse_uuid(arguments.get("group_order_id"))
                projected = await _projected_group_subtotal(session, group_id, arguments)
                if projected is not None and projected > stated_budget_inr:
                    return ToolGateDecision(False, "BUDGET_EXCEEDED")

        return ToolGateDecision(True)


def _parse_uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        return None


async def _current_group_subtotal(session: AsyncSession, group_id: uuid.UUID) -> int:
    rows = (
        await session.execute(
            select(Dish.price_inr, GroupOrderItem.qty)
            .join(Dish, Dish.id == GroupOrderItem.dish_id)
            .where(GroupOrderItem.group_order_id == group_id)
        )
    ).all()
    return sum(int(price) * int(qty) for price, qty in rows)


async def _projected_group_subtotal(
    session: AsyncSession,
    group_id: uuid.UUID | None,
    arguments: dict[str, Any],
) -> int | None:
    if group_id is None:
        return None
    dish_id = arguments.get("dish_id")
    qty = arguments.get("qty", 1)
    if not isinstance(dish_id, str) or not dish_id:
        return None
    if not isinstance(qty, int) or isinstance(qty, bool) or not 1 <= qty <= 20:
        return None
    dish = await session.get(Dish, dish_id)
    if dish is None:
        return None
    subtotal = await _current_group_subtotal(session, group_id)
    return subtotal + int(dish.price_inr) * qty


async def _current_cart_subtotal(session: AsyncSession, user_id: uuid.UUID) -> int:
    rows = (
        await session.execute(
            select(Dish.price_inr, CartItem.qty)
            .join(Cart, Cart.id == CartItem.cart_id)
            .join(Dish, Dish.id == CartItem.dish_id)
            .where(Cart.user_id == user_id)
        )
    ).all()
    return sum(int(price) * int(qty) for price, qty in rows)


async def _projected_cart_subtotal(
    session: AsyncSession,
    user_id: uuid.UUID,
    arguments: dict[str, Any],
) -> int | None:
    """Return the projected cart total for a valid add_to_cart mutation, or None."""
    dish_id = arguments.get("dish_id")
    if not isinstance(dish_id, str) or not dish_id:
        return None
    dish = await session.get(Dish, dish_id)
    if dish is None:
        return None
    qty = arguments.get("qty", 1)
    mode = arguments.get("mode", "add")
    replace_cart = bool(arguments.get("replace_cart", False))
    if not isinstance(qty, int) or isinstance(qty, bool) or not isinstance(mode, str):
        return None
    if mode == "add" and not 1 <= qty <= 20:
        return None
    if mode == "set" and not 0 <= qty <= 20:
        return None
    if mode not in {"add", "set"}:
        return None

    cart = await session.scalar(select(Cart).where(Cart.user_id == user_id))
    existing: dict[str, tuple[int, int]] = {}
    if cart is not None:
        if cart.restaurant_id is not None and cart.restaurant_id != dish.restaurant_id:
            if not replace_cart:
                # The MCP service rejects the restaurant mismatch before pricing.
                return None
        else:
            rows = (
                await session.execute(
                    select(CartItem.dish_id, CartItem.qty, Dish.price_inr)
                    .join(Dish, Dish.id == CartItem.dish_id)
                    .where(CartItem.cart_id == cart.id)
                )
            ).all()
            existing = {str(did): (int(item_qty), int(price)) for did, item_qty, price in rows}

    current_qty, _ = existing.get(dish.id, (0, dish.price_inr))
    if mode == "add":
        new_qty = current_qty + qty
        if new_qty > 20:
            return None
        existing[dish.id] = (new_qty, dish.price_inr)
    elif qty == 0:
        existing.pop(dish.id, None)
    else:
        existing[dish.id] = (qty, dish.price_inr)
    return sum(price * item_qty for item_qty, price in existing.values())


def _confirmation_snapshot(row: Confirmation | None) -> ConfirmationSnapshot | None:
    if row is None:
        return None
    snapshot = row.snapshot if isinstance(row.snapshot, dict) else {}
    raw_budget = snapshot.get("budget_inr")
    budget_inr = (
        raw_budget if isinstance(raw_budget, int) and not isinstance(raw_budget, bool) else None
    )
    return ConfirmationSnapshot(
        id=row.id,
        user_id=row.user_id,
        used_at=row.used_at,
        expires_at=_utc(row.expires_at),
        requires_high_value_ack=row.requires_high_value_ack,
        total_inr=row.total_inr,
        budget_inr=budget_inr,
        budget_enforced=snapshot.get("budget_enforced") is True,
        kind=row.kind,
        group_order_id=row.group_order_id,
    )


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
