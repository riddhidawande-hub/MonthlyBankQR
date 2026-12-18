"""Stage 15D additive columns for automatic bank sync scheduling, pause/resume, and retries.

Revision ID: 20261208_0002
Revises: 20261208_0001
Create Date: 2026-12-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261208_0002"
down_revision: Union[str, None] = "20261208_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    bc_cols = {c["name"] for c in inspector.get_columns("bank_connections")}
    if "next_sync_at" not in bc_cols:
        op.add_column("bank_connections", sa.Column("next_sync_at", sa.DateTime(timezone=True), nullable=True))
    if "last_sync_status" not in bc_cols:
        op.add_column("bank_connections", sa.Column("last_sync_status", sa.String(length=30), nullable=True))
    if "is_sync_paused" not in bc_cols:
        op.add_column(
            "bank_connections",
            sa.Column("is_sync_paused", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        )
    if "retry_count" not in bc_cols:
        op.add_column(
            "bank_connections",
            sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        )

    sal_cols = {c["name"] for c in inspector.get_columns("sync_audit_logs")}
    if "failed_count" not in sal_cols:
        op.add_column(
            "sync_audit_logs",
            sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
        )
    if "error_category" not in sal_cols:
        op.add_column("sync_audit_logs", sa.Column("error_category", sa.String(length=60), nullable=True))
    if "retry_count" not in sal_cols:
        op.add_column(
            "sync_audit_logs",
            sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    sal_cols = {c["name"] for c in inspector.get_columns("sync_audit_logs")}
    for col in ("retry_count", "error_category", "failed_count"):
        if col in sal_cols:
            op.drop_column("sync_audit_logs", col)

    bc_cols = {c["name"] for c in inspector.get_columns("bank_connections")}
    for col in ("retry_count", "is_sync_paused", "last_sync_status", "next_sync_at"):
        if col in bc_cols:
            op.drop_column("bank_connections", col)
