"""phase9b_group_order

Revision ID: phase9b_group_order
Revises: phase7_budget_guard
Create Date: 2026-12-24 22:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "phase9b_group_order"
down_revision: str | Sequence[str] | None = "phase7_budget_guard"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "group_orders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("host_user_id", sa.Uuid(), nullable=False),
        sa.Column("token", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now()),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("total_inr", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["host_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_group_orders_token", "group_orders", ["token"], unique=True)

    op.create_table(
        "group_order_participants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("group_order_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(), nullable=False, server_default="participant"),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now()),
        sa.Column("left_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["group_order_id"], ["group_orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_group_order_participants_group_id", "group_order_participants", ["group_order_id"])

    op.create_table(
        "group_order_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("group_order_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.Text(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("qty", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["group_order_id"], ["group_orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_group_order_items_group_id", "group_order_items", ["group_order_id"])

    op.add_column("group_orders", sa.Column(
        "pending_confirmation_id", sa.Uuid(), nullable=True
    ))
    op.create_foreign_key(
        "fk_group_orders_confirmation", "group_orders", "confirmations",
        ["pending_confirmation_id"], ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_group_orders_confirmation", "group_orders", type_="foreignkey")
    op.drop_column("group_orders", "pending_confirmation_id")
    op.drop_table("group_order_items")
    op.drop_index("ix_group_order_participants_group_id", "group_order_participants")
    op.drop_table("group_order_participants")
    op.drop_index("ix_group_orders_token", "group_orders")
    op.drop_table("group_orders")
