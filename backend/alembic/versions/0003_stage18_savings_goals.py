"""Stage 18 additive savings_goals table.

Revision ID: 20261208_0003
Revises: 20261208_0002
Create Date: 2026-12-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261208_0003"
down_revision: Union[str, None] = "20261208_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "savings_goals" not in set(inspector.get_table_names()):
        op.create_table(
            "savings_goals",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("title", sa.String(length=120), nullable=False),
            sa.Column("target_amount", sa.Numeric(14, 2), nullable=False),
            sa.Column("saved_amount", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
            sa.Column("target_date", sa.Date(), nullable=True),
            sa.Column("notes", sa.String(length=255), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.CheckConstraint("target_amount > 0", name="ck_savings_goals_target_positive"),
            sa.CheckConstraint("saved_amount >= 0", name="ck_savings_goals_saved_non_negative"),
        )
        op.create_index("ix_savings_goals_user_id", "savings_goals", ["user_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "savings_goals" in set(inspector.get_table_names()):
        op.drop_table("savings_goals")
