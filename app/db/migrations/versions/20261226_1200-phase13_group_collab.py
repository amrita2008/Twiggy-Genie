"""phase13_group_collab

Revision ID: phase13_group_collab
Revises: phase12_group_placement
Create Date: 2026-12-26 12:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "phase13_group_collab"
down_revision: str | Sequence[str] | None = "phase12_group_placement"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "group_orders",
        sa.Column("restaurant_id", sa.Text(), nullable=True),
    )
    op.create_foreign_key(
        "fk_group_orders_restaurant_id",
        "group_orders",
        "restaurants",
        ["restaurant_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_group_orders_restaurant_id",
        "group_orders",
        ["restaurant_id"],
        unique=False,
    )
    op.add_column(
        "group_orders",
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "group_orders",
        sa.Column("token_revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        "UPDATE group_orders "
        "SET token_expires_at = created_at + interval '7 days' "
        "WHERE token_expires_at IS NULL"
    )


def downgrade() -> None:
    op.drop_column("group_orders", "token_revoked_at")
    op.drop_column("group_orders", "token_expires_at")
    op.drop_index("ix_group_orders_restaurant_id", table_name="group_orders")
    op.drop_constraint(
        "fk_group_orders_restaurant_id", "group_orders", type_="foreignkey"
    )
    op.drop_column("group_orders", "restaurant_id")
