"""ReconciliationMatch ORM model for bank-to-UPI transaction reconciliation."""

from datetime import datetime
from typing import TYPE_CHECKING, Optional
import uuid

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.transaction import Transaction
    from app.models.user import User


class ReconciliationMatch(Base, TimestampMixin):
    """Tracks matched or uncertain bank-vs-UPI transaction pairs without deleting originals."""

    __tablename__ = "reconciliation_matches"
    __table_args__ = (
        CheckConstraint(
            "status IN ('auto_linked', 'pending_review', 'confirmed_duplicate', 'marked_distinct')",
            name="ck_reconciliation_status",
        ),
        CheckConstraint(
            "bank_transaction_id <> upi_transaction_id",
            name="ck_reconciliation_distinct_txns",
        ),
        UniqueConstraint(
            "user_id",
            "bank_transaction_id",
            "upi_transaction_id",
            name="uq_reconciliation_pair",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    bank_transaction_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("transactions.id", ondelete="CASCADE"),
        index=True,
    )
    upi_transaction_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("transactions.id", ondelete="CASCADE"),
        index=True,
    )
    match_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    match_reason: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default="pending_review", index=True, nullable=False
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    user: Mapped["User"] = relationship(back_populates="reconciliation_matches")
    bank_transaction: Mapped["Transaction"] = relationship(
        foreign_keys=[bank_transaction_id]
    )
    upi_transaction: Mapped["Transaction"] = relationship(
        foreign_keys=[upi_transaction_id]
    )
