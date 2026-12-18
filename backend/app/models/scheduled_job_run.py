"""ScheduledJobRun ORM model for idempotent monthly report & QR execution history."""

from datetime import datetime
from typing import Optional
import uuid

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class ScheduledJobRun(Base, TimestampMixin):
    """Tracks one idempotent monthly report + QR job execution per (user_id, month)."""

    __tablename__ = "scheduled_job_runs"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "scheduled_month",
            name="uq_scheduled_job_user_month",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    schedule_config_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("scheduling_configurations.id", ondelete="SET NULL"),
        nullable=True,
    )
    scheduled_month: Mapped[str] = mapped_column(
        String(7), index=True, nullable=False
    )  # YYYY-MM
    trigger_type: Mapped[str] = mapped_column(
        String(20), default="automatic", nullable=False
    )  # automatic, manual, retry
    status: Mapped[str] = mapped_column(
        String(30), default="pending", index=True, nullable=False
    )  # pending, running, completed, failed, skipped_no_data
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    next_retry_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    report_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reports.id", ondelete="SET NULL"),
        nullable=True,
    )
    qr_token_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("qr_tokens.id", ondelete="SET NULL"),
        nullable=True,
    )
    report_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    qr_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
