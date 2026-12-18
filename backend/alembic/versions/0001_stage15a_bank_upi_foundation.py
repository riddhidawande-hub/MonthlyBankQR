"""Stage 15A additive foundation for bank connections, AA consents, sync logs, and UPI reconciliation.

Revision ID: 20261208_0001
Revises:
Create Date: 2026-12-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261208_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "bank_connections" not in existing_tables:
        op.create_table(
            "bank_connections",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("payment_source_id", sa.Uuid(as_uuid=True), sa.ForeignKey("payment_sources.id", ondelete="SET NULL"), nullable=True),
            sa.Column("provider", sa.String(length=40), nullable=False),
            sa.Column("fip_id", sa.String(length=80), nullable=True),
            sa.Column("institution_name", sa.String(length=120), nullable=False),
            sa.Column("masked_account", sa.String(length=32), nullable=True),
            sa.Column("status", sa.String(length=30), nullable=False, server_default="pending_consent"),
            sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_sync_error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.CheckConstraint(
                "status IN ('pending_consent', 'active', 'expired', 'revoked', 'disconnected', 'error')",
                name="ck_bank_connections_status",
            ),
            sa.UniqueConstraint(
                "user_id",
                "provider",
                "fip_id",
                "masked_account",
                name="uq_bank_conn_user_provider_fip_acct",
            ),
        )
        op.create_index("ix_bank_connections_user_id", "bank_connections", ["user_id"])
        op.create_index("ix_bank_connections_provider", "bank_connections", ["provider"])
        op.create_index("ix_bank_connections_status", "bank_connections", ["status"])

    if "aa_consents" not in existing_tables:
        op.create_table(
            "aa_consents",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("connection_id", sa.Uuid(as_uuid=True), sa.ForeignKey("bank_connections.id", ondelete="CASCADE"), nullable=False),
            sa.Column("consent_handle", sa.String(length=120), nullable=False),
            sa.Column("consent_id", sa.String(length=120), nullable=True),
            sa.Column("purpose_code", sa.String(length=60), nullable=False),
            sa.Column("status", sa.String(length=30), nullable=False, server_default="pending"),
            sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True),
            sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("encrypted_token_blob", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.CheckConstraint(
                "status IN ('pending', 'active', 'rejected', 'expired', 'revoked')",
                name="ck_aa_consents_status",
            ),
            sa.UniqueConstraint("consent_handle", name="uq_aa_consents_consent_handle"),
            sa.UniqueConstraint("consent_id", name="uq_aa_consents_consent_id"),
        )
        op.create_index("ix_aa_consents_user_id", "aa_consents", ["user_id"])
        op.create_index("ix_aa_consents_connection_id", "aa_consents", ["connection_id"])
        op.create_index("ix_aa_consents_consent_handle", "aa_consents", ["consent_handle"], unique=True)
        op.create_index("ix_aa_consents_consent_id", "aa_consents", ["consent_id"], unique=True)
        op.create_index("ix_aa_consents_status", "aa_consents", ["status"])

    if "sync_audit_logs" not in existing_tables:
        op.create_table(
            "sync_audit_logs",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("connection_id", sa.Uuid(as_uuid=True), sa.ForeignKey("bank_connections.id", ondelete="CASCADE"), nullable=False),
            sa.Column("trigger_type", sa.String(length=30), nullable=False),
            sa.Column("status", sa.String(length=30), nullable=False),
            sa.Column("fetched_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("imported_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("duplicate_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("error_summary", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.CheckConstraint(
                "trigger_type IN ('manual', 'scheduler', 'webhook')",
                name="ck_sync_audit_trigger",
            ),
            sa.CheckConstraint(
                "status IN ('started', 'succeeded', 'failed')",
                name="ck_sync_audit_status",
            ),
        )
        op.create_index("ix_sync_audit_logs_user_id", "sync_audit_logs", ["user_id"])
        op.create_index("ix_sync_audit_logs_connection_id", "sync_audit_logs", ["connection_id"])
        op.create_index("ix_sync_audit_logs_status", "sync_audit_logs", ["status"])

    if "reconciliation_matches" not in existing_tables:
        op.create_table(
            "reconciliation_matches",
            sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("user_id", sa.Uuid(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("bank_transaction_id", sa.Uuid(as_uuid=True), sa.ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False),
            sa.Column("upi_transaction_id", sa.Uuid(as_uuid=True), sa.ForeignKey("transactions.id", ondelete="CASCADE"), nullable=False),
            sa.Column("match_confidence", sa.Float(), nullable=False),
            sa.Column("match_reason", sa.String(length=120), nullable=False),
            sa.Column("status", sa.String(length=30), nullable=False, server_default="pending_review"),
            sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.CheckConstraint(
                "status IN ('auto_linked', 'pending_review', 'confirmed_duplicate', 'marked_distinct')",
                name="ck_reconciliation_status",
            ),
            sa.CheckConstraint(
                "bank_transaction_id <> upi_transaction_id",
                name="ck_reconciliation_distinct_txns",
            ),
            sa.UniqueConstraint(
                "user_id",
                "bank_transaction_id",
                "upi_transaction_id",
                name="uq_reconciliation_pair",
            ),
        )
        op.create_index("ix_reconciliation_matches_user_id", "reconciliation_matches", ["user_id"])
        op.create_index("ix_reconciliation_matches_bank_transaction_id", "reconciliation_matches", ["bank_transaction_id"])
        op.create_index("ix_reconciliation_matches_upi_transaction_id", "reconciliation_matches", ["upi_transaction_id"])
        op.create_index("ix_reconciliation_matches_status", "reconciliation_matches", ["status"])

    txn_cols = {col["name"] for col in inspector.get_columns("transactions")}
    txn_indexes = {idx["name"] for idx in inspector.get_indexes("transactions")}

    if "source_origin" not in txn_cols:
        op.add_column(
            "transactions",
            sa.Column("source_origin", sa.String(length=40), nullable=False, server_default="statement_upload"),
        )
    if "ix_transactions_source_origin" not in txn_indexes:
        op.create_index("ix_transactions_source_origin", "transactions", ["source_origin"])

    if "external_txn_id" not in txn_cols:
        op.add_column(
            "transactions",
            sa.Column("external_txn_id", sa.String(length=120), nullable=True),
        )
    if "ix_transactions_external_txn_id" not in txn_indexes:
        op.create_index("ix_transactions_external_txn_id", "transactions", ["external_txn_id"])

    if "is_reconciled_duplicate" not in txn_cols:
        op.add_column(
            "transactions",
            sa.Column("is_reconciled_duplicate", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        )
    if "ix_transactions_is_reconciled_duplicate" not in txn_indexes:
        op.create_index("ix_transactions_is_reconciled_duplicate", "transactions", ["is_reconciled_duplicate"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    txn_cols = {col["name"] for col in inspector.get_columns("transactions")}
    txn_indexes = {idx["name"] for idx in inspector.get_indexes("transactions")}
    for idx_name in ("ix_transactions_is_reconciled_duplicate", "ix_transactions_external_txn_id", "ix_transactions_source_origin"):
        if idx_name in txn_indexes:
            op.drop_index(idx_name, table_name="transactions")
    for col_name in ("is_reconciled_duplicate", "external_txn_id", "source_origin"):
        if col_name in txn_cols:
            op.drop_column("transactions", col_name)

    for tbl in ("reconciliation_matches", "sync_audit_logs", "aa_consents", "bank_connections"):
        if tbl in existing_tables:
            op.drop_table(tbl)
