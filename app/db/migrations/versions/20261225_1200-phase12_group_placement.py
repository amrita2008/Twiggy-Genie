"""phase12_group_placement

Revision ID: phase12_group_placement
Revises: phase9b_group_order
Create Date: 2026-12-25 12:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "phase12_group_placement"
down_revision: str | Sequence[str] | None = "phase9b_group_order"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "confirmations",
        sa.Column("kind", sa.Text(), nullable=False, server_default=sa.text("'order'")),
    )
    op.add_column("confirmations", sa.Column("group_order_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_confirmations_group_order_id",
        "confirmations",
        "group_orders",
        ["group_order_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_confirmations_group_order_id", "confirmations", ["group_order_id"], unique=False
    )

    op.add_column("orders", sa.Column("group_order_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_orders_group_order_id",
        "orders",
        "group_orders",
        ["group_order_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_unique_constraint("uq_orders_group_order_id", "orders", ["group_order_id"])

    op.add_column(
        "order_items",
        sa.Column(
            "id",
            sa.Uuid(),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
    )
    op.add_column("order_items", sa.Column("user_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_order_items_user_id",
        "order_items",
        "users",
        ["user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.drop_constraint("order_items_pkey", "order_items", type_="primary")
    op.create_primary_key("order_items_pkey", "order_items", ["id"])
    op.create_index("ix_order_items_order_id", "order_items", ["order_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_order_items_order_id", table_name="order_items")
    op.drop_constraint("order_items_pkey", "order_items", type_="primary")
    op.create_primary_key("order_items_pkey", "order_items", ["order_id", "dish_id"])
    op.drop_constraint("fk_order_items_user_id", "order_items", type_="foreignkey")
    op.drop_column("order_items", "user_id")
    op.drop_column("order_items", "id")

    op.drop_constraint("uq_orders_group_order_id", "orders", type_="unique")
    op.drop_constraint("fk_orders_group_order_id", "orders", type_="foreignkey")
    op.drop_column("orders", "group_order_id")

    op.drop_index("ix_confirmations_group_order_id", table_name="confirmations")
    op.drop_constraint("fk_confirmations_group_order_id", "confirmations", type_="foreignkey")
    op.drop_column("confirmations", "group_order_id")
    op.drop_column("confirmations", "kind")
