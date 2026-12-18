"""Transaction ORM model."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Numeric,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.payment_source import PaymentSource
    from app.models.statement import Statement
    from app.models.user import User


class Transaction(Base, TimestampMixin):
    """Normalized financial transaction with ML categorization and anomaly flags."""

    __tablename__ = "transactions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    statement_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("statements.id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    payment_source_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payment_sources.id", ondelete="SET NULL"),
        nullable=True,
    )
    transaction_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    merchant_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    balance: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    transaction_type: Mapped[str] = mapped_column(
        String(20), nullable=False
    )  # debit, credit
    transaction_nature: Mapped[str] = mapped_column(
        String(30), default="standard", nullable=False
    )  # standard, refund, reversal, transfer, manual
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    category: Mapped[str] = mapped_column(
        String(80), default="Other", index=True, nullable=False
    )
    is_category_locked: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    original_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_modified_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_deleted: Mapped[bool] = mapped_column(
        Boolean, default=False, index=True, nullable=False
    )
    deleted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    predicted_category: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    category_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    is_anomaly: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    anomaly_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    reference_id: Mapped[Optional[str]] = mapped_column(
        String(120), index=True, nullable=True
    )
    dedup_hash: Mapped[Optional[str]] = mapped_column(
        String(64), index=True, nullable=True
    )
    source_origin: Mapped[str] = mapped_column(
        String(40),
        default="statement_upload",
        server_default="statement_upload",
        index=True,
        nullable=False,
    )
    external_txn_id: Mapped[Optional[str]] = mapped_column(
        String(120), index=True, nullable=True
    )
    is_reconciled_duplicate: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
        index=True,
        nullable=False,
    )

    user: Mapped["User"] = relationship(back_populates="transactions")
    statement: Mapped[Optional["Statement"]] = relationship(
        back_populates="transactions"
    )
    payment_source: Mapped[Optional["PaymentSource"]] = relationship(
        back_populates="transactions"
    )
