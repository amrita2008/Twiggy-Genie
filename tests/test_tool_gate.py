"""Deterministic unit tests for the Tool Gate approval logic."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.agent.tool_gate import (
    ApprovalSnapshot,
    ConfirmationSnapshot,
    ToolGate,
    evaluate_place_group_order,
    evaluate_place_order,
)


def _ids() -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    return uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


def _snap(
    *,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    confirmation_id: uuid.UUID,
    now: datetime,
    approved: bool = True,
    high_value_acked: bool = False,
    requires_high_value_ack: bool = False,
    consumed: bool = False,
    expires_delta: timedelta = timedelta(minutes=5),
) -> ApprovalSnapshot:
    return ApprovalSnapshot(
        id=uuid.uuid4(),
        user_id=user_id,
        session_id=session_id,
        confirmation_id=confirmation_id,
        requires_high_value_ack=requires_high_value_ack,
        approved_at=now - timedelta(seconds=1) if approved else None,
        high_value_acked_at=now - timedelta(seconds=1) if high_value_acked else None,
        consumed_at=now - timedelta(seconds=1) if consumed else None,
        expires_at=now + expires_delta,
    )


def _conf(
    *,
    user_id: uuid.UUID,
    confirmation_id: uuid.UUID,
    now: datetime,
    used: bool = False,
    requires_high_value_ack: bool = False,
    expires_delta: timedelta = timedelta(minutes=5),
) -> ConfirmationSnapshot:
    return ConfirmationSnapshot(
        id=confirmation_id,
        user_id=user_id,
        used_at=now - timedelta(seconds=1) if used else None,
        expires_at=now + expires_delta,
        requires_high_value_ack=requires_high_value_ack,
    )


def test_place_order_without_approval_blocked() -> None:
    now = datetime.now(UTC)
    user_id, session_id, confirmation_id = _ids()
    decision = evaluate_place_order(
        requested_confirmation_id=confirmation_id,
        user_id=user_id,
        session_id=session_id,
        approval=None,
        other_approval_exists=False,
        confirmation=None,
        now=now,
    )
    assert decision.allowed is False
    assert decision.reason == "PLACE_ORDER_REQUIRES_APPROVAL"


def test_model_claim_of_approval_is_not_trusted() -> None:
    # Approval state is explicit; no API exists for model text to grant it.
    now = datetime.now(UTC)
    user_id, session_id, confirmation_id = _ids()
    decision = evaluate_place_order(
        requested_confirmation_id=confirmation_id,
        user_id=user_id,
        session_id=session_id,
        approval=_snap(
            user_id=user_id,
            session_id=session_id,
            confirmation_id=confirmation_id,
            now=now,
            approved=False,
        ),
        other_approval_exists=False,
        confirmation=_conf(user_id=user_id, confirmation_id=confirmation_id, now=now),
        now=now,
    )
    assert decision.allowed is False
    assert decision.reason == "PLACE_ORDER_REQUIRES_APPROVAL"


def test_invented_confirmation_id_rejected() -> None:
    now = datetime.now(UTC)
    user_id, session_id, confirmation_id = _ids()
    approval = _snap(
        user_id=user_id,
        session_id=session_id,
        confirmation_id=confirmation_id,
        now=now,
    )
    decision = evaluate_place_order(
        requested_confirmation_id=uuid.uuid4(),
        user_id=user_id,
        session_id=session_id,
        approval=None,
        other_approval_exists=True,
        confirmation=None,
        now=now,
    )
    assert decision.allowed is False
    assert decision.reason == "APPROVAL_CONFIRMATION_MISMATCH"
    assert approval.confirmation_id == confirmation_id


def test_expired_confirmation_rejected() -> None:
    now = datetime.now(UTC)
    user_id, session_id, confirmation_id = _ids()
    decision = evaluate_place_order(
        requested_confirmation_id=confirmation_id,
        user_id=user_id,
        session_id=session_id,
        approval=_snap(
            user_id=user_id,
            session_id=session_id,
            confirmation_id=confirmation_id,
            now=now,
            expires_delta=timedelta(seconds=-1),
        ),
        other_approval_exists=False,
        confirmation=_conf(
            user_id=user_id,
            confirmation_id=confirmation_id,
            now=now,
            expires_delta=timedelta(seconds=-1),
        ),
        now=now,
    )
    assert decision.allowed is False
    assert decision.reason == "CONFIRMATION_EXPIRED"


def test_used_confirmation_cannot_be_replayed() -> None:
    now = datetime.now(UTC)
    user_id, session_id, confirmation_id = _ids()
    decision = evaluate_place_order(
        requested_confirmation_id=confirmation_id,
        user_id=user_id,
        session_id=session_id,
        approval=_snap(
            user_id=user_id,
            session_id=session_id,
            confirmation_id=confirmation_id,
            now=now,
        ),
        other_approval_exists=False,
        confirmation=_conf(user_id=user_id, confirmation_id=confirmation_id, now=now, used=True),
        now=now,
    )
    assert decision.allowed is False
    assert decision.reason == "CONFIRMATION_USED"


def test_consumed_approval_cannot_be_reused() -> None:
    now = datetime.now(UTC)
    user_id, session_id, confirmation_id = _ids()
    decision = evaluate_place_order(
        requested_confirmation_id=confirmation_id,
        user_id=user_id,
        session_id=session_id,
        approval=_snap(
            user_id=user_id,
            session_id=session_id,
            confirmation_id=confirmation_id,
            now=now,
            consumed=True,
        ),
        other_approval_exists=False,
        confirmation=_conf(user_id=user_id, confirmation_id=confirmation_id, now=now),
        now=now,
    )
    assert decision.allowed is False
    assert decision.reason == "CONFIRMATION_USED"


def test_approval_from_another_user_rejected() -> None:
    now = datetime.now(UTC)
    user_id, session_id, confirmation_id = _ids()
    other_user, other_session, _ = _ids()
    decision = evaluate_place_order(
        requested_confirmation_id=confirmation_id,
        user_id=user_id,
        session_id=session_id,
        approval=_snap(
            user_id=other_user,
            session_id=other_session,
            confirmation_id=confirmation_id,
            now=now,
        ),
        other_approval_exists=True,
        confirmation=None,
        now=now,
    )
    assert decision.allowed is False
    assert decision.reason == "APPROVAL_CONFIRMATION_MISMATCH"


def test_approval_from_another_conversation_rejected() -> None:
    now = datetime.now(UTC)
    user_id, session_id, confirmation_id = _ids()
    other_session = uuid.uuid4()
    decision = evaluate_place_order(
        requested_confirmation_id=confirmation_id,
        user_id=user_id,
        session_id=session_id,
        approval=_snap(
            user_id=user_id,
            session_id=other_session,
            confirmation_id=confirmation_id,
            now=now,
        ),
        other_approval_exists=True,
        confirmation=None,
        now=now,
    )
    assert decision.allowed is False
    assert decision.reason == "APPROVAL_CONFIRMATION_MISMATCH"


def test_approval_for_different_confirmation_rejected() -> None:
    now = datetime.now(UTC)
    user_id, session_id, confirmation_id = _ids()
    decision = evaluate_place_order(
        requested_confirmation_id=confirmation_id,
        user_id=user_id,
        session_id=session_id,
        approval=_snap(
            user_id=user_id,
            session_id=session_id,
            confirmation_id=uuid.uuid4(),
            now=now,
        ),
        other_approval_exists=False,
        confirmation=None,
        now=now,
    )
    assert decision.allowed is False
    assert decision.reason == "APPROVAL_CONFIRMATION_MISMATCH"


def test_high_value_order_requires_acknowledgement() -> None:
    now = datetime.now(UTC)
    user_id, session_id, confirmation_id = _ids()
    decision = evaluate_place_order(
        requested_confirmation_id=confirmation_id,
        user_id=user_id,
        session_id=session_id,
        approval=_snap(
            user_id=user_id,
            session_id=session_id,
            confirmation_id=confirmation_id,
            now=now,
            requires_high_value_ack=True,
        ),
        other_approval_exists=False,
        confirmation=_conf(
            user_id=user_id,
            confirmation_id=confirmation_id,
            now=now,
            requires_high_value_ack=True,
        ),
        now=now,
    )
    assert decision.allowed is False
    assert decision.reason == "HIGH_VALUE_ACK_REQUIRED"


def test_high_value_acknowledgement_without_order_approval_rejected() -> None:
    now = datetime.now(UTC)
    user_id, session_id, confirmation_id = _ids()
    decision = evaluate_place_order(
        requested_confirmation_id=confirmation_id,
        user_id=user_id,
        session_id=session_id,
        approval=_snap(
            user_id=user_id,
            session_id=session_id,
            confirmation_id=confirmation_id,
            now=now,
            approved=False,
            high_value_acked=True,
            requires_high_value_ack=True,
        ),
        other_approval_exists=False,
        confirmation=_conf(
            user_id=user_id,
            confirmation_id=confirmation_id,
            now=now,
            requires_high_value_ack=True,
        ),
        now=now,
    )
    assert decision.allowed is False
    assert decision.reason == "PLACE_ORDER_REQUIRES_APPROVAL"


def test_high_value_order_allowed_after_both_approvals() -> None:
    now = datetime.now(UTC)
    user_id, session_id, confirmation_id = _ids()
    decision = evaluate_place_order(
        requested_confirmation_id=confirmation_id,
        user_id=user_id,
        session_id=session_id,
        approval=_snap(
            user_id=user_id,
            session_id=session_id,
            confirmation_id=confirmation_id,
            now=now,
            high_value_acked=True,
            requires_high_value_ack=True,
        ),
        other_approval_exists=False,
        confirmation=_conf(
            user_id=user_id,
            confirmation_id=confirmation_id,
            now=now,
            requires_high_value_ack=True,
        ),
        now=now,
    )
    assert decision.allowed is True
    assert decision.acknowledge_high_value is True
    assert decision.approval_id is not None


def test_valid_approval_allowed_for_low_value_order() -> None:
    now = datetime.now(UTC)
    user_id, session_id, confirmation_id = _ids()
    decision = evaluate_place_order(
        requested_confirmation_id=str(confirmation_id),
        user_id=user_id,
        session_id=session_id,
        approval=_snap(
            user_id=user_id,
            session_id=session_id,
            confirmation_id=confirmation_id,
            now=now,
        ),
        other_approval_exists=False,
        confirmation=_conf(user_id=user_id, confirmation_id=confirmation_id, now=now),
        now=now,
    )
    assert decision.allowed is True
    assert decision.acknowledge_high_value is False


@pytest.mark.asyncio
async def test_cancel_order_without_explicit_intent_blocked() -> None:
    gate = ToolGate()
    decision = await gate.evaluate(
        None,  # type: ignore[arg-type]
        tool_name="cancel_order",
        arguments={"order_id": str(uuid.uuid4())},
        user_id=uuid.uuid4(),
        session_id=uuid.uuid4(),
        explicit_cancel_intent=False,
    )
    assert decision.allowed is False
    assert decision.reason == "CANCEL_ORDER_REQUIRES_EXPLICIT_INTENT"


@pytest.mark.asyncio
async def test_cancel_order_with_explicit_intent_allowed() -> None:
    gate = ToolGate()
    decision = await gate.evaluate(
        None,  # type: ignore[arg-type]
        tool_name="cancel_order",
        arguments={"order_id": str(uuid.uuid4())},
        user_id=uuid.uuid4(),
        session_id=uuid.uuid4(),
        explicit_cancel_intent=True,
    )
    assert decision.allowed is True


@pytest.mark.asyncio
async def test_unknown_tool_blocked() -> None:
    gate = ToolGate()
    decision = await gate.evaluate(
        None,  # type: ignore[arg-type]
        tool_name="drop_database",
        arguments={},
        user_id=uuid.uuid4(),
        session_id=uuid.uuid4(),
    )
    assert decision.allowed is False
    assert (decision.reason or "").startswith("UNKNOWN_TOOL:")


def test_denied_decision_does_not_acknowledge_high_value() -> None:
    from app.agent.tool_gate import ToolGateDecision

    denied = ToolGateDecision(False, "PLACE_ORDER_REQUIRES_APPROVAL")
    assert denied.acknowledge_high_value is False


def _group_conf(
    *,
    user_id: uuid.UUID,
    confirmation_id: uuid.UUID,
    group_id: uuid.UUID,
    now: datetime,
    total_inr: int = 300,
    budget_inr: int | None = None,
    budget_enforced: bool = False,
    requires_high_value_ack: bool = False,
) -> ConfirmationSnapshot:
    return ConfirmationSnapshot(
        id=confirmation_id,
        user_id=user_id,
        used_at=None,
        expires_at=now + timedelta(minutes=5),
        requires_high_value_ack=requires_high_value_ack,
        total_inr=total_inr,
        budget_inr=budget_inr,
        budget_enforced=budget_enforced,
        kind="group",
        group_order_id=group_id,
    )


def test_group_order_with_matching_budget_allowed() -> None:
    now = datetime.now(UTC)
    user_id, session_id, confirmation_id = _ids()
    group_id = uuid.uuid4()
    decision = evaluate_place_group_order(
        requested_group_id=group_id,
        requested_confirmation_id=confirmation_id,
        user_id=user_id,
        session_id=session_id,
        approval=_snap(
            user_id=user_id,
            session_id=session_id,
            confirmation_id=confirmation_id,
            now=now,
        ),
        other_approval_exists=False,
        confirmation=_group_conf(
            user_id=user_id,
            confirmation_id=confirmation_id,
            group_id=group_id,
            now=now,
            budget_inr=400,
            budget_enforced=True,
        ),
        stated_budget_inr=400,
        now=now,
    )
    assert decision.allowed is True


def test_group_order_budget_mismatch_or_overage_blocked() -> None:
    now = datetime.now(UTC)
    user_id, session_id, confirmation_id = _ids()
    group_id = uuid.uuid4()
    approval = _snap(
        user_id=user_id,
        session_id=session_id,
        confirmation_id=confirmation_id,
        now=now,
    )
    mismatch = evaluate_place_group_order(
        requested_group_id=group_id,
        requested_confirmation_id=confirmation_id,
        user_id=user_id,
        session_id=session_id,
        approval=approval,
        other_approval_exists=False,
        confirmation=_group_conf(
            user_id=user_id,
            confirmation_id=confirmation_id,
            group_id=group_id,
            now=now,
            budget_inr=400,
            budget_enforced=True,
        ),
        stated_budget_inr=350,
        now=now,
    )
    assert mismatch.allowed is False
    assert mismatch.reason == "BUDGET_CHANGED"

    overage = evaluate_place_group_order(
        requested_group_id=group_id,
        requested_confirmation_id=confirmation_id,
        user_id=user_id,
        session_id=session_id,
        approval=approval,
        other_approval_exists=False,
        confirmation=_group_conf(
            user_id=user_id,
            confirmation_id=confirmation_id,
            group_id=group_id,
            now=now,
            total_inr=500,
            budget_inr=400,
            budget_enforced=True,
        ),
        stated_budget_inr=400,
        now=now,
    )
    assert overage.allowed is False
    assert overage.reason == "BUDGET_EXCEEDED"
