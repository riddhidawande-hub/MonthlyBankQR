"""AAConsent ORM model for explicit Account Aggregator customer consent tracking."""

from datetime import datetime
from typing import TYPE_CHECKING, Optional
import uuid

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.bank_connection import BankConnection
    from app.models.user import User


class AAConsent(Base, TimestampMixin):
    """Explicit, purpose-specific, time-bound Account Aggregator consent record."""

    __tablename__ = "aa_consents"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'active', 'rejected', 'expired', 'revoked')",
            name="ck_aa_consents_status",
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
    consent_handle: Mapped[str] = mapped_column(
        String(120), unique=True, index=True, nullable=False
    )
    consent_id: Mapped[Optional[str]] = mapped_column(
        String(120), unique=True, index=True, nullable=True
    )
    purpose_code: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default="pending", index=True, nullable=False
    )
    valid_from: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    valid_until: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    encrypted_token_blob: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    user: Mapped["User"] = relationship(back_populates="aa_consents")
    connection: Mapped["BankConnection"] = relationship(back_populates="consents")
