"""SyncAuditLog ORM model for bank synchronization audit records."""

from typing import TYPE_CHECKING, Optional
import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.bank_connection import BankConnection
    from app.models.user import User


class SyncAuditLog(Base, TimestampMixin):
    """Sanitized audit trail for manual, scheduled, and webhook-triggered sync runs."""

    __tablename__ = "sync_audit_logs"
    __table_args__ = (
        CheckConstraint(
            "trigger_type IN ('manual', 'scheduler', 'webhook')",
            name="ck_sync_audit_trigger",
        ),
        CheckConstraint(
            "status IN ('started', 'succeeded', 'failed')",
            name="ck_sync_audit_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    connection_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("bank_connections.id", ondelete="CASCADE"),
        index=True,
    )
    trigger_type: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(30), index=True, nullable=False)
    fetched_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    imported_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    error_category: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    retry_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    error_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    user: Mapped["User"] = relationship(back_populates="sync_audit_logs")
    connection: Mapped["BankConnection"] = relationship(back_populates="sync_logs")
