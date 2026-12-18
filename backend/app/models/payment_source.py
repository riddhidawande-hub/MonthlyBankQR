"""PaymentSource ORM model."""

import uuid
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import Boolean, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.statement import Statement
    from app.models.transaction import Transaction
    from app.models.user import User


class PaymentSource(Base, TimestampMixin):
    """User-declared bank account, card, or UPI source metadata (no credentials)."""

    __tablename__ = "payment_sources"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    source_name: Mapped[str] = mapped_column(String(100), nullable=False)
    source_type: Mapped[str] = mapped_column(
        String(40), nullable=False
    )  # bank_account, credit_card, upi_handle, wallet
    institution_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    masked_identifier: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    user: Mapped["User"] = relationship(back_populates="payment_sources")
    statements: Mapped[List["Statement"]] = relationship(
        back_populates="payment_source"
    )
    transactions: Mapped[List["Transaction"]] = relationship(
        back_populates="payment_source"
    )
