"""Budget ORM model."""

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, Numeric, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User


class Budget(Base, TimestampMixin):
    """Monthly category budget limit configured by a user."""

    __tablename__ = "budgets"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    category: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    monthly_limit: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    alert_threshold_pct: Mapped[int] = mapped_column(
        Integer, default=80, nullable=False
    )
    month_year: Mapped[str] = mapped_column(
        String(7), index=True, nullable=False
    )  # Format: YYYY-MM
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)

    user: Mapped["User"] = relationship(back_populates="budgets")
