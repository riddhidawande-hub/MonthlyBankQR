"""Pydantic schemas for Stage 10 automatic monthly scheduling and job history."""

from datetime import datetime
from typing import Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field


class ScheduleConfigResponse(BaseModel):
    """User's monthly scheduler configuration and status."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    task_name: str
    frequency: str
    day_of_month: int
    timezone: str
    run_hour_ist: int
    run_minute_ist: int
    max_retries: int
    is_enabled: bool
    include_pdf_report: bool
    include_anomaly_digest: bool
    last_run_at: Optional[datetime]
    last_success_at: Optional[datetime]
    last_failure_at: Optional[datetime]
    last_error: Optional[str]
    next_run_at: Optional[datetime]


class ScheduleConfigUpdateRequest(BaseModel):
    """Update scheduler enabled state or IST execution time."""

    is_enabled: Optional[bool] = None
    run_hour_ist: Optional[int] = Field(default=None, ge=0, le=23)
    run_minute_ist: Optional[int] = Field(default=None, ge=0, le=59)
    max_retries: Optional[int] = Field(default=None, ge=1, le=5)
    include_pdf_report: Optional[bool] = None
    include_anomaly_digest: Optional[bool] = None


class ManualRunRequest(BaseModel):
    """Trigger manual monthly report + QR generation for a completed month."""

    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


class ScheduledJobRunResponse(BaseModel):
    """Execution history item for a monthly report + QR job."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    scheduled_month: str
    trigger_type: str
    status: str
    attempt_count: int
    max_attempts: int
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    next_retry_at: Optional[datetime]
    last_error: Optional[str]
    report_id: Optional[uuid.UUID]
    qr_token_id: Optional[uuid.UUID]
    report_status: Optional[str]
    qr_status: Optional[str]
    created_at: datetime


class JobExecutionActionResponse(BaseModel):
    """Outcome of a manual run or retry action."""

    outcome: str
    message: str
    job: ScheduledJobRunResponse
