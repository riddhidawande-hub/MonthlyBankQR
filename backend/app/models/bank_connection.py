"""BankConnection ORM model for authorized Account Aggregator bank links."""

from datetime import datetime
from typing import TYPE_CHECKING, List, Optional
import uuid

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.aa_consent import AAConsent
    from app.models.payment_source import PaymentSource
    from app.models.sync_audit_log import SyncAuditLog
    from app.models.user import User


class BankConnection(Base, TimestampMixin):
    """Authorized bank connection metadata (never stores PINs, OTPs, or banking passwords)."""

    __tablename__ = "bank_connections"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_consent', 'active', 'expired', 'revoked', 'disconnected', 'error')",
            name="ck_bank_connections_status",
        ),
        UniqueConstraint(
            "user_id",
            "provider",
            "fip_id",
            "masked_account",
            name="uq_bank_conn_user_provider_fip_acct",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    payment_source_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payment_sources.id", ondelete="SET NULL"),
        nullable=True,
    )
    provider: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    fip_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    institution_name: Mapped[str] = mapped_column(String(120), nullable=False)
    masked_account: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(
        String(30), default="pending_consent", index=True, nullable=False
    )
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    next_sync_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_sync_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    last_sync_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_sync_paused: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    retry_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="bank_connections")
    payment_source: Mapped[Optional["PaymentSource"]] = relationship()
    consents: Mapped[List["AAConsent"]] = relationship(
        back_populates="connection", cascade="all, delete-orphan"
    )
    sync_logs: Mapped[List["SyncAuditLog"]] = relationship(
        back_populates="connection", cascade="all, delete-orphan"
    )
