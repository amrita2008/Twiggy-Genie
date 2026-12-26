"""phase7_budget_guard

Revision ID: phase7_budget_guard
Revises: phase5_agent_approvals
Create Date: 2026-12-24 16:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "phase7_budget_guard"
down_revision: str | Sequence[str] | None = "phase5_agent_approvals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "chat_sessions",
        sa.Column("stated_budget_inr", sa.Integer(), nullable=True),
    )
    op.create_check_constraint(
        "ck_chat_sessions_stated_budget_positive",
        "chat_sessions",
        "stated_budget_inr IS NULL OR stated_budget_inr > 0",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_chat_sessions_stated_budget_positive", "chat_sessions", type_="check"
    )
    op.drop_column("chat_sessions", "stated_budget_inr")
