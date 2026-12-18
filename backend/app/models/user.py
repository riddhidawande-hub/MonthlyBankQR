"""User ORM model."""

import uuid
from typing import TYPE_CHECKING, List

from sqlalchemy import Boolean, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.aa_consent import AAConsent
    from app.models.bank_connection import BankConnection
    from app.models.budget import Budget
    from app.models.payment_source import PaymentSource
    from app.models.qr_token import QRToken
    from app.models.reconciliation_match import ReconciliationMatch
    from app.models.report import Report
    from app.models.savings_goal import SavingsGoal
    from app.models.schedule_config import ScheduleConfig
    from app.models.spending_insight import SpendingInsight
    from app.models.statement import Statement
    from app.models.sync_audit_log import SyncAuditLog
    from app.models.transaction import Transaction


class User(Base, TimestampMixin):
    """Registered user account."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    email: Mapped[str] = mapped_column(
        String(255), unique=True, index=True, nullable=False
    )
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    default_currency: Mapped[str] = mapped_column(
        String(10), default="INR", nullable=False
    )

    # Relationships
    payment_sources: Mapped[List["PaymentSource"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    statements: Mapped[List["Statement"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    transactions: Mapped[List["Transaction"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    budgets: Mapped[List["Budget"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    reports: Mapped[List["Report"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    qr_tokens: Mapped[List["QRToken"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    spending_insights: Mapped[List["SpendingInsight"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    schedule_configs: Mapped[List["ScheduleConfig"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    bank_connections: Mapped[List["BankConnection"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    aa_consents: Mapped[List["AAConsent"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    sync_audit_logs: Mapped[List["SyncAuditLog"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    reconciliation_matches: Mapped[List["ReconciliationMatch"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    savings_goals: Mapped[List["SavingsGoal"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
