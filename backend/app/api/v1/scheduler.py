"""Protected Stage 10 scheduler configuration, job history, manual run, and retry endpoints."""

from typing import Annotated, List
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ensure_resource_owner, get_current_user
from app.db.session import get_db
from app.models.scheduled_job_run import ScheduledJobRun
from app.models.user import User
from app.schemas.scheduler import (
    JobExecutionActionResponse,
    ManualRunRequest,
    ScheduleConfigResponse,
    ScheduleConfigUpdateRequest,
    ScheduledJobRunResponse,
)
from app.services.scheduler_service import (
    compute_next_run_ist,
    execute_monthly_job_for_user,
    get_now_ist,
    get_or_create_schedule_config,
)

router = APIRouter(prefix="/scheduler", tags=["Auto Scheduling"])


@router.get("/config", response_model=ScheduleConfigResponse)
def get_scheduler_config(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ScheduleConfigResponse:
    """Get or initialize the authenticated user's monthly scheduler configuration."""
    cfg = get_or_create_schedule_config(db, current_user.id)
    return ScheduleConfigResponse.model_validate(cfg)


@router.patch("/config", response_model=ScheduleConfigResponse)
def update_scheduler_config(
    payload: ScheduleConfigUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ScheduleConfigResponse:
    """Update scheduler enabled state or IST execution time for the authenticated user."""
    cfg = get_or_create_schedule_config(db, current_user.id)
    if payload.is_enabled is not None:
        cfg.is_enabled = payload.is_enabled
    if payload.run_hour_ist is not None:
        cfg.run_hour_ist = payload.run_hour_ist
    if payload.run_minute_ist is not None:
        cfg.run_minute_ist = payload.run_minute_ist
    if payload.max_retries is not None:
        cfg.max_retries = payload.max_retries
    if payload.include_pdf_report is not None:
        cfg.include_pdf_report = payload.include_pdf_report
    if payload.include_anomaly_digest is not None:
        cfg.include_anomaly_digest = payload.include_anomaly_digest

    cfg.next_run_at = compute_next_run_ist(
        cfg.run_hour_ist, cfg.run_minute_ist, get_now_ist()
    ).astimezone(timezone.utc)
    db.commit()
    db.refresh(cfg)
    return ScheduleConfigResponse.model_validate(cfg)


@router.get("/jobs", response_model=List[ScheduledJobRunResponse])
def list_scheduler_jobs(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> List[ScheduledJobRunResponse]:
    """List monthly job execution history owned by the authenticated user."""
    rows = db.scalars(
        select(ScheduledJobRun)
        .where(ScheduledJobRun.user_id == current_user.id)
        .order_by(ScheduledJobRun.scheduled_month.desc())
    ).all()
    return [ScheduledJobRunResponse.model_validate(r) for r in rows]


@router.get("/jobs/{job_id}", response_model=ScheduledJobRunResponse)
def get_scheduler_job(
    job_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ScheduledJobRunResponse:
    """Retrieve a single job status after verifying user ownership."""
    job = db.get(ScheduledJobRun, job_id)
    ensure_resource_owner(job, current_user)
    return ScheduledJobRunResponse.model_validate(job)


@router.post("/run", response_model=JobExecutionActionResponse)
def trigger_manual_monthly_run(
    payload: ManualRunRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> JobExecutionActionResponse:
    """Manually trigger idempotent report + QR generation for a completed month."""
    try:
        res = execute_monthly_job_for_user(
            db, current_user, payload.month, trigger_type="manual"
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    return JobExecutionActionResponse(
        outcome=res["outcome"],
        message=res["message"],
        job=ScheduledJobRunResponse.model_validate(res["job"]),
    )


@router.post("/jobs/{job_id}/retry", response_model=JobExecutionActionResponse)
def retry_failed_job(
    job_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> JobExecutionActionResponse:
    """Retry a failed or skipped monthly job after verifying ownership."""
    job = db.get(ScheduledJobRun, job_id)
    ensure_resource_owner(job, current_user)
    assert job is not None

    if job.status == "completed":
        return JobExecutionActionResponse(
            outcome="already_completed",
            message=f"Job for {job.scheduled_month} is already completed.",
            job=ScheduledJobRunResponse.model_validate(job),
        )

    res = execute_monthly_job_for_user(
        db,
        current_user,
        job.scheduled_month,
        trigger_type="retry",
        is_retry=True,
    )
    return JobExecutionActionResponse(
        outcome=res["outcome"],
        message=res["message"],
        job=ScheduledJobRunResponse.model_validate(res["job"]),
    )
