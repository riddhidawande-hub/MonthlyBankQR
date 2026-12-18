"""Idempotent monthly report & QR scheduling service using Asia/Kolkata timezone."""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.qr_token import QRToken
from app.models.report import Report
from app.models.schedule_config import ScheduleConfig
from app.models.scheduled_job_run import ScheduledJobRun
from app.models.transaction import Transaction
from app.models.user import User
from app.services.pdf_report_service import generate_monthly_pdf_report
from app.services.qr_service import issue_new_qr_for_existing_report

IST_TZ = ZoneInfo("Asia/Kolkata")
STALE_LOCK_MINUTES = 10


def get_now_ist(reference_now: Optional[datetime] = None) -> datetime:
    """Return current or reference timestamp localized to Asia/Kolkata."""
    if reference_now is None:
        return datetime.now(IST_TZ)
    if reference_now.tzinfo is None:
        return reference_now.replace(tzinfo=timezone.utc).astimezone(IST_TZ)
    return reference_now.astimezone(IST_TZ)


def get_previous_completed_month(now_ist: Optional[datetime] = None) -> str:
    """Return YYYY-MM for the calendar month immediately preceding now_ist."""
    dt = get_now_ist(now_ist)
    if dt.month == 1:
        return f"{dt.year - 1:04d}-12"
    return f"{dt.year:04d}-{dt.month - 1:02d}"


def compute_next_run_ist(
    run_hour_ist: int = 6,
    run_minute_ist: int = 0,
    now_ist: Optional[datetime] = None,
) -> datetime:
    """Compute next 1st-of-month execution timestamp in Asia/Kolkata."""
    dt = get_now_ist(now_ist)
    candidate = dt.replace(
        day=1, hour=run_hour_ist, minute=run_minute_ist, second=0, microsecond=0
    )
    if dt < candidate:
        return candidate
    if dt.month == 12:
        return candidate.replace(year=dt.year + 1, month=1)
    return candidate.replace(month=dt.month + 1)


def get_or_create_schedule_config(
    db: Session,
    user_id: uuid.UUID,
    now_ist: Optional[datetime] = None,
) -> ScheduleConfig:
    """Retrieve or initialize the user's default 06:00 AM IST monthly schedule."""
    config = db.scalar(
        select(ScheduleConfig).where(ScheduleConfig.user_id == user_id)
    )
    if config is not None:
        return config

    settings = get_settings()
    dt_now = get_now_ist(now_ist)
    config = ScheduleConfig(
        user_id=user_id,
        task_name="Monthly PDF Report & QR Generation",
        frequency="monthly",
        day_of_month=1,
        timezone="Asia/Kolkata",
        run_hour_ist=settings.SCHEDULER_DEFAULT_HOUR_IST,
        run_minute_ist=settings.SCHEDULER_DEFAULT_MINUTE_IST,
        max_retries=3,
        is_enabled=True,
        include_pdf_report=True,
        include_anomaly_digest=True,
        next_run_at=compute_next_run_ist(
            settings.SCHEDULER_DEFAULT_HOUR_IST,
            settings.SCHEDULER_DEFAULT_MINUTE_IST,
            dt_now,
        ).astimezone(timezone.utc),
    )
    db.add(config)
    db.commit()
    db.refresh(config)
    return config


def _count_month_transactions(
    db: Session, user_id: uuid.UUID, target_month: str
) -> int:
    year, month = map(int, target_month.split("-"))
    start_dt = datetime(year, month, 1, tzinfo=IST_TZ).astimezone(timezone.utc)
    if month == 12:
        end_dt = datetime(year + 1, 1, 1, tzinfo=IST_TZ).astimezone(timezone.utc)
    else:
        end_dt = datetime(year, month + 1, 1, tzinfo=IST_TZ).astimezone(timezone.utc)

    count = db.scalar(
        select(func.count(Transaction.id)).where(
            Transaction.user_id == user_id,
            Transaction.is_deleted.is_(False),
            Transaction.is_reconciled_duplicate.is_(False),
            Transaction.transaction_date >= start_dt,
            Transaction.transaction_date < end_dt,
        )
    )
    return int(count or 0)


def execute_monthly_job_for_user(
    db: Session,
    user: User,
    target_month: str,
    trigger_type: str = "automatic",
    is_retry: bool = False,
    now_ist: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Idempotently generate report + QR for a completed month with concurrency & retry safety."""
    dt_now = get_now_ist(now_ist)
    current_month_key = dt_now.strftime("%Y-%m")
    if target_month >= current_month_key:
        raise ValueError(
            f"Target month '{target_month}' is not yet a completed month (current: {current_month_key})."
        )

    config = get_or_create_schedule_config(db, user.id, now_ist=dt_now)

    # Acquire or create idempotent job record for (user_id, target_month)
    job = db.scalar(
        select(ScheduledJobRun).where(
            ScheduledJobRun.user_id == user.id,
            ScheduledJobRun.scheduled_month == target_month,
        )
    )

    if job is None:
        job = ScheduledJobRun(
            user_id=user.id,
            schedule_config_id=config.id,
            scheduled_month=target_month,
            trigger_type=trigger_type,
            status="running",
            attempt_count=1,
            max_attempts=config.max_retries,
            started_at=dt_now,
        )
        db.add(job)
        try:
            db.commit()
            db.refresh(job)
        except IntegrityError:
            db.rollback()
            job = db.scalar(
                select(ScheduledJobRun).where(
                    ScheduledJobRun.user_id == user.id,
                    ScheduledJobRun.scheduled_month == target_month,
                )
            )
            if job is None:
                raise
            return {
                "job": job,
                "outcome": "concurrent_skipped",
                "message": f"Concurrent job already exists for {target_month}.",
            }
    else:
        if job.status == "completed":
            return {
                "job": job,
                "outcome": "already_completed",
                "message": f"Report and QR already completed for {target_month}.",
            }

        if job.status == "running" and job.started_at is not None:
            started_utc = (
                job.started_at
                if job.started_at.tzinfo
                else job.started_at.replace(tzinfo=timezone.utc)
            )
            age = dt_now.astimezone(timezone.utc) - started_utc
            if age < timedelta(minutes=STALE_LOCK_MINUTES):
                return {
                    "job": job,
                    "outcome": "concurrent_skipped",
                    "message": f"Job for {target_month} is currently running.",
                }

        if job.status == "failed" and not is_retry and trigger_type == "automatic":
            if job.attempt_count >= job.max_attempts:
                return {
                    "job": job,
                    "outcome": "max_retries_reached",
                    "message": f"Max retry attempts ({job.max_attempts}) reached for {target_month}.",
                }

        job.status = "running"
        job.trigger_type = "retry" if is_retry else trigger_type
        job.attempt_count += 1
        job.started_at = dt_now
        job.last_error = None
        db.commit()
        db.refresh(job)

    try:
        # Check if finalized report + active QR already exist for target_month
        existing_report = db.scalar(
            select(Report)
            .where(
                Report.user_id == user.id,
                Report.report_month == target_month,
                Report.status == "generated",
            )
            .order_by(Report.version.desc())
        )
        if existing_report is not None and existing_report.pdf_sha256:
            active_qr = db.scalar(
                select(QRToken).where(
                    QRToken.user_id == user.id,
                    QRToken.report_id == existing_report.id,
                    QRToken.status == "active",
                )
            )
            if active_qr is None:
                active_qr, _ = issue_new_qr_for_existing_report(
                    db, user.id, existing_report, force_regenerate=False
                )

            job.report_id = existing_report.id
            job.qr_token_id = active_qr.id
            job.report_status = existing_report.status
            job.qr_status = active_qr.status
            job.status = "completed"
            job.completed_at = dt_now
            job.next_retry_at = None
            config.last_run_at = dt_now
            config.last_success_at = dt_now
            config.last_error = None
            config.next_run_at = compute_next_run_ist(
                config.run_hour_ist, config.run_minute_ist, dt_now
            ).astimezone(timezone.utc)
            db.commit()
            db.refresh(job)
            return {
                "job": job,
                "outcome": "linked_existing",
                "message": f"Linked existing finalized report and QR for {target_month}.",
            }

        # Verify sufficient financial data exists before generating
        txn_count = _count_month_transactions(db, user.id, target_month)
        if txn_count == 0:
            job.status = "skipped_no_data"
            job.completed_at = dt_now
            job.last_error = f"No active transactions recorded for {target_month}."
            config.last_run_at = dt_now
            config.next_run_at = compute_next_run_ist(
                config.run_hour_ist, config.run_minute_ist, dt_now
            ).astimezone(timezone.utc)
            db.commit()
            db.refresh(job)
            return {
                "job": job,
                "outcome": "skipped_no_data",
                "message": job.last_error,
            }

        # Generate PDF (Stage 8) + embedded QR & checksum (Stage 9)
        report = generate_monthly_pdf_report(db, user, target_month)
        qr_record = db.scalar(
            select(QRToken).where(
                QRToken.user_id == user.id,
                QRToken.report_id == report.id,
                QRToken.status == "active",
            )
        )

        job.report_id = report.id
        job.qr_token_id = qr_record.id if qr_record else None
        job.report_status = report.status
        job.qr_status = qr_record.status if qr_record else "missing"
        job.status = "completed"
        job.completed_at = dt_now
        job.next_retry_at = None

        config.last_run_at = dt_now
        config.last_success_at = dt_now
        config.last_error = None
        config.next_run_at = compute_next_run_ist(
            config.run_hour_ist, config.run_minute_ist, dt_now
        )
        db.commit()
        db.refresh(job)

        return {
            "job": job,
            "outcome": "completed",
            "message": f"Generated PDF v{report.version} and QR for {target_month}.",
        }
    except Exception as exc:
        err_msg = str(exc)
        job.status = "failed"
        job.last_error = err_msg
        backoff_minutes = min(60, 2 ** max(1, job.attempt_count))
        job.next_retry_at = dt_now + timedelta(minutes=backoff_minutes)

        config.last_run_at = dt_now
        config.last_failure_at = dt_now
        config.last_error = err_msg
        db.commit()
        db.refresh(job)
        return {
            "job": job,
            "outcome": "failed",
            "message": f"Job failed: {err_msg}",
        }


_SCHEDULER_ADVISORY_LOCK_ID = 88421001


def run_due_scheduled_jobs(
    db: Session, now_ist: Optional[datetime] = None
) -> List[Dict[str, Any]]:
    """Run all due monthly schedules and eligible failed-job retries with PG advisory lock."""
    is_postgres = (
        db.bind is not None and db.bind.dialect.name == "postgresql"
    )
    if is_postgres:
        acquired = db.scalar(
            text("SELECT pg_try_advisory_lock(:lock_id)"),
            {"lock_id": _SCHEDULER_ADVISORY_LOCK_ID},
        )
        if not acquired:
            return []

    try:
        return _run_due_scheduled_jobs_inner(db, now_ist=now_ist)
    finally:
        if is_postgres:
            db.execute(
                text("SELECT pg_advisory_unlock(:lock_id)"),
                {"lock_id": _SCHEDULER_ADVISORY_LOCK_ID},
            )


def _run_due_scheduled_jobs_inner(
    db: Session, now_ist: Optional[datetime] = None
) -> List[Dict[str, Any]]:
    """Inner execution of due monthly schedules and eligible failed-job retries."""
    dt_now = get_now_ist(now_ist)
    prev_month = get_previous_completed_month(dt_now)
    results: List[Dict[str, Any]] = []

    configs = list(
        db.scalars(select(ScheduleConfig).where(ScheduleConfig.is_enabled.is_(True))).all()
    )
    for cfg in configs:
        user = db.get(User, cfg.user_id)
        if user is None or not user.is_active:
            continue

        # Check if scheduled time has arrived (on/after 1st of month at run_hour_ist:run_minute_ist)
        due = False
        if cfg.next_run_at is None:
            due = dt_now.day == 1 and (dt_now.hour, dt_now.minute) >= (
                cfg.run_hour_ist,
                cfg.run_minute_ist,
            )
        else:
            next_ist = (
                cfg.next_run_at.astimezone(IST_TZ)
                if cfg.next_run_at.tzinfo
                else cfg.next_run_at.replace(tzinfo=timezone.utc).astimezone(IST_TZ)
            )
            due = dt_now >= next_ist

        if due:
            results.append(
                execute_monthly_job_for_user(
                    db, user, prev_month, trigger_type="automatic", now_ist=dt_now
                )
            )

    # Check failed jobs eligible for automatic backoff retry
    failed_jobs = list(
        db.scalars(
            select(ScheduledJobRun).where(
                ScheduledJobRun.status == "failed",
                ScheduledJobRun.attempt_count < ScheduledJobRun.max_attempts,
            )
        ).all()
    )
    for f_job in failed_jobs:
        if f_job.next_retry_at is not None:
            retry_ist = (
                f_job.next_retry_at.astimezone(IST_TZ)
                if f_job.next_retry_at.tzinfo
                else f_job.next_retry_at.replace(tzinfo=timezone.utc).astimezone(IST_TZ)
            )
            if dt_now < retry_ist:
                continue
        user = db.get(User, f_job.user_id)
        if user is None or not user.is_active:
            continue
        results.append(
            execute_monthly_job_for_user(
                db,
                user,
                f_job.scheduled_month,
                trigger_type="retry",
                is_retry=True,
                now_ist=dt_now,
            )
        )

    return results
