"""Database initialization helper to create tables and apply safe additive columns."""

from sqlalchemy import inspect, text

from app.db.base import Base
from app.db.session import engine
import app.models  # noqa: F401  Ensure all ORM models are registered on Base.metadata


def _add_column_if_missing(table_name: str, column_name: str, column_ddl: str) -> None:
    """Non-destructively add a missing column to an existing table."""
    inspector = inspect(engine)
    if not inspector.has_table(table_name):
        return
    existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
    if column_name not in existing_cols:
        with engine.begin() as conn:
            conn.execute(
                text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_ddl}")
            )


def init_db() -> None:
    """Create all database tables and apply non-destructive Stage 3 column additions."""
    Base.metadata.create_all(bind=engine)

    # Safe additive columns for existing Stage 1/2 databases
    _add_column_if_missing("transactions", "balance", "NUMERIC(14, 2)")
    _add_column_if_missing(
        "transactions",
        "transaction_nature",
        "VARCHAR(30) NOT NULL DEFAULT 'standard'",
    )
    _add_column_if_missing("transactions", "dedup_hash", "VARCHAR(64)")
    _add_column_if_missing(
        "transactions",
        "is_category_locked",
        "BOOLEAN NOT NULL DEFAULT FALSE",
    )
    _add_column_if_missing("transactions", "original_description", "TEXT")
    _add_column_if_missing(
        "transactions", "last_modified_at", "TIMESTAMP WITH TIME ZONE"
    )
    _add_column_if_missing(
        "transactions", "is_deleted", "BOOLEAN NOT NULL DEFAULT FALSE"
    )
    _add_column_if_missing("transactions", "deleted_at", "TIMESTAMP WITH TIME ZONE")
    _add_column_if_missing(
        "transactions",
        "source_origin",
        "VARCHAR(40) NOT NULL DEFAULT 'statement_upload'",
    )
    _add_column_if_missing("transactions", "external_txn_id", "VARCHAR(120)")
    _add_column_if_missing(
        "transactions",
        "is_reconciled_duplicate",
        "BOOLEAN NOT NULL DEFAULT FALSE",
    )

    _add_column_if_missing(
        "statements", "imported_count", "INTEGER NOT NULL DEFAULT 0"
    )
    _add_column_if_missing(
        "statements", "duplicate_count", "INTEGER NOT NULL DEFAULT 0"
    )
    _add_column_if_missing("statements", "invalid_count", "INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing("statements", "parser_strategy", "VARCHAR(50)")
    _add_column_if_missing("statements", "preview_json", "JSON")

    _add_column_if_missing("spending_insights", "transaction_id", "UUID")
    _add_column_if_missing(
        "spending_insights", "is_dismissed", "BOOLEAN NOT NULL DEFAULT FALSE"
    )
    _add_column_if_missing(
        "spending_insights", "dismissed_at", "TIMESTAMP WITH TIME ZONE"
    )

    _add_column_if_missing("reports", "version", "INTEGER NOT NULL DEFAULT 1")
    _add_column_if_missing(
        "reports", "transaction_count", "INTEGER NOT NULL DEFAULT 0"
    )
    _add_column_if_missing("reports", "savings_percentage", "DOUBLE PRECISION")
    _add_column_if_missing(
        "reports", "is_incomplete_month", "BOOLEAN NOT NULL DEFAULT FALSE"
    )
    _add_column_if_missing("reports", "error_message", "TEXT")
    _add_column_if_missing("reports", "pdf_sha256", "VARCHAR(64)")

    _add_column_if_missing("qr_tokens", "report_id", "UUID")
    _add_column_if_missing("qr_tokens", "report_month", "VARCHAR(7)")
    _add_column_if_missing("qr_tokens", "report_version", "INTEGER")
    _add_column_if_missing("qr_tokens", "token_hash", "VARCHAR(64)")
    _add_column_if_missing("qr_tokens", "qr_image_path", "VARCHAR(500)")
    _add_column_if_missing(
        "qr_tokens", "is_development_only", "BOOLEAN NOT NULL DEFAULT TRUE"
    )
    _add_column_if_missing("qr_tokens", "revoked_at", "TIMESTAMP WITH TIME ZONE")
    _add_column_if_missing(
        "qr_tokens", "last_verified_at", "TIMESTAMP WITH TIME ZONE"
    )

    _add_column_if_missing(
        "scheduling_configurations",
        "timezone",
        "VARCHAR(64) NOT NULL DEFAULT 'Asia/Kolkata'",
    )
    _add_column_if_missing(
        "scheduling_configurations",
        "run_hour_ist",
        "INTEGER NOT NULL DEFAULT 6",
    )
    _add_column_if_missing(
        "scheduling_configurations",
        "run_minute_ist",
        "INTEGER NOT NULL DEFAULT 0",
    )
    _add_column_if_missing(
        "scheduling_configurations",
        "max_retries",
        "INTEGER NOT NULL DEFAULT 3",
    )
    _add_column_if_missing(
        "scheduling_configurations",
        "last_success_at",
        "TIMESTAMP WITH TIME ZONE",
    )
    _add_column_if_missing(
        "scheduling_configurations",
        "last_failure_at",
        "TIMESTAMP WITH TIME ZONE",
    )
    _add_column_if_missing("scheduling_configurations", "last_error", "TEXT")


if __name__ == "__main__":
    init_db()
    print("Database tables created and updated successfully.")
