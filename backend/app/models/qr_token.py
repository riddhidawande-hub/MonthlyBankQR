"""QRToken ORM model for report verification QR tokens (stores only token hashes)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User


class QRToken(Base, TimestampMixin):
    """Verification QR token metadata associated with a finalized monthly report."""

    __tablename__ = "qr_tokens"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    report_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reports.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    report_month: Mapped[Optional[str]] = mapped_column(String(7), nullable=True)
    report_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    token_hash: Mapped[Optional[str]] = mapped_column(
        String(64), unique=True, index=True, nullable=True
    )
    token_reference: Mapped[str] = mapped_column(
        String(64), unique=True, index=True, nullable=False
    )
    qr_image_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    is_development_only: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    payee_name: Mapped[str] = mapped_column(
        String(120), default="MonthlyBankQR Report Verification", nullable=False
    )
    payee_vpa: Mapped[str] = mapped_column(
        String(120), default="verification@monthlybankqr", nullable=False
    )
    amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    purpose_note: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    qr_uri: Mapped[str] = mapped_column(
        String(512), default="verification://report", nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(30), default="active", nullable=False
    )  # active, revoked, expired, archived
    revoked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_verified_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    user: Mapped["User"] = relationship(back_populates="qr_tokens")
