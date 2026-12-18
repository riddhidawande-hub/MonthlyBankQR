"""Stage 10 tests: IST monthly scheduling, idempotency, concurrency, retry, crash recovery, isolation, and PostgreSQL."""

from datetime import datetime, timedelta, timezone
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.db.base import Base
from app.db.session import SessionLocal, check_database_connection, get_db
import app.models  # noqa: F401
from app.models.qr_token import QRToken
from app.models.report import Report
from app.models.schedule_config import ScheduleConfig
from app.models.scheduled_job_run import ScheduledJobRun
from app.models.user import User
from app.services.scheduler_service import (
    IST_TZ,
    compute_next_run_ist,
    execute_monthly_job_for_user,
    get_previous_completed_month,
    run_due_scheduled_jobs,
)
from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """TestClient with isolated SQLite DB and SCHEDULER_ENABLED=false for deterministic tests."""
    monkeypatch.setenv("SECRET_KEY", "stage10-test-ephemeral-signing-key-32b!")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("REPORT_DIR", str(tmp_path / "reports"))
    monkeypatch.setenv("QR_DIR", str(tmp_path / "qr_codes"))
    monkeypatch.setenv("MODEL_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    get_settings.cache_clear()

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client, TestingSessionLocal
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    get_settings.cache_clear()


def _auth_headers(client: TestClient, email: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Sched User", "password": "Password123!"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_ist_previous_month_and_first_day_schedule() -> None:
    """Verify 2027-01-01 -> 2026-12 and 06:00 AM IST first-day scheduling."""
    jan1_early = datetime(2027, 1, 1, 5, 30, tzinfo=IST_TZ)
    assert get_previous_completed_month(jan1_early) == "2026-12"
    next_early = compute_next_run_ist(6, 0, jan1_early)
    assert next_early == datetime(2027, 1, 1, 6, 0, tzinfo=IST_TZ)

    jan1_after = datetime(2027, 1, 1, 6, 5, tzinfo=IST_TZ)
    next_after = compute_next_run_ist(6, 0, jan1_after)
    assert next_after == datetime(2027, 2, 1, 6, 0, tzinfo=IST_TZ)


def test_automatic_execution_idempotency_and_missing_data(client) -> None:
    """Verify automatic 1st-of-month execution, idempotency (no duplicates), and missing-data skip."""
    test_client, SessionCls = client
    h_with_data = _auth_headers(test_client, "sched_data@example.com")
    h_empty = _auth_headers(test_client, "sched_empty@example.com")

    # Seed Dec 2026 transaction for user 1
    test_client.post(
        "/api/v1/transactions/manual",
        headers=h_with_data,
        json={
            "transaction_date": "2026-12-10T10:00:00Z",
            "description": "Dec Utility Bill",
            "debit": "1500.00",
            "category": "Bills & Utilities",
        },
    )

    # Ensure both users have enabled schedules due on 2027-01-01 06:00 IST
    for h in (h_with_data, h_empty):
        cfg = test_client.get("/api/v1/scheduler/config", headers=h).json()
        assert cfg["timezone"] == "Asia/Kolkata"
        assert cfg["run_hour_ist"] == 6

    with SessionCls() as db:
        due_time = datetime(2027, 1, 1, 6, 5, tzinfo=IST_TZ)
        for cfg in db.scalars(select(ScheduleConfig)).all():
            cfg.next_run_at = datetime(2027, 1, 1, 6, 0, tzinfo=IST_TZ).astimezone(
                timezone.utc
            )
        db.commit()

        results = run_due_scheduled_jobs(db, now_ist=due_time)
        assert len(results) == 2
        outcomes = {r["outcome"] for r in results}
        assert "completed" in outcomes
        assert "skipped_no_data" in outcomes

        # Verify exactly 1 report and 1 active QR for user 1, 0 for empty user
        u1 = db.scalar(select(User).where(User.email == "sched_data@example.com"))
        assert u1 is not None
        assert len(db.scalars(select(Report).where(Report.user_id == u1.id)).all()) == 1
        assert len(db.scalars(select(QRToken).where(QRToken.user_id == u1.id)).all()) == 1

        # Idempotent re-run for 2026-12 does NOT create duplicate report or QR
        again = execute_monthly_job_for_user(
            db, u1, "2026-12", trigger_type="manual", now_ist=due_time
        )
        assert again["outcome"] == "already_completed"
        assert len(db.scalars(select(Report).where(Report.user_id == u1.id)).all()) == 1


def test_concurrency_crash_recovery_and_retry_after_failure(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify concurrent lock, stale lock recovery after crash, and retry after failure."""
    test_client, SessionCls = client
    headers = _auth_headers(test_client, "sched_retry@example.com")
    test_client.post(
        "/api/v1/transactions/manual",
        headers=headers,
        json={
            "transaction_date": "2026-11-15T10:00:00Z",
            "description": "Nov Expense",
            "debit": "800.00",
            "category": "Shopping",
        },
    )

    # Simulate PDF failure on first attempt
    def boom(*_args, **_kwargs):
        raise RuntimeError("Simulated PDF failure")

    import app.services.scheduler_service as sched_mod

    monkeypatch.setattr(sched_mod, "generate_monthly_pdf_report", boom)
    fail_res = test_client.post(
        "/api/v1/scheduler/run",
        headers=headers,
        json={"month": "2026-11"},
    )
    assert fail_res.status_code == 200
    assert fail_res.json()["outcome"] == "failed"
    assert fail_res.json()["job"]["status"] == "failed"
    assert fail_res.json()["job"]["attempt_count"] == 1
    job_id = fail_res.json()["job"]["id"]

    # Restore real generator and retry
    monkeypatch.undo()
    retry_res = test_client.post(
        f"/api/v1/scheduler/jobs/{job_id}/retry",
        headers=headers,
    )
    assert retry_res.status_code == 200
    assert retry_res.json()["outcome"] == "completed"
    assert retry_res.json()["job"]["status"] == "completed"
    assert retry_res.json()["job"]["attempt_count"] == 2

    # Test concurrent lock & stale crash recovery on 2026-10
    with SessionCls() as db:
        u = db.scalar(select(User).where(User.email == "sched_retry@example.com"))
        assert u is not None
        now_ist = datetime(2026, 12, 8, 20, 0, tzinfo=IST_TZ)
        fresh_running = ScheduledJobRun(
            user_id=u.id,
            scheduled_month="2026-10",
            trigger_type="automatic",
            status="running",
            attempt_count=1,
            started_at=now_ist - timedelta(minutes=2),
        )
        db.add(fresh_running)
        db.commit()

        conc = execute_monthly_job_for_user(db, u, "2026-10", now_ist=now_ist)
        assert conc["outcome"] == "concurrent_skipped"

        # Age lock past 10 min (worker crash) -> recovers cleanly
        fresh_running.started_at = now_ist - timedelta(minutes=15)
        db.commit()
        recovered = execute_monthly_job_for_user(db, u, "2026-10", now_ist=now_ist)
        assert recovered["outcome"] == "skipped_no_data"


def test_scheduler_manual_validation_and_user_isolation(client) -> None:
    """Reject incomplete future months and prevent cross-user job access."""
    test_client, _ = client
    h_a = _auth_headers(test_client, "sched_a@example.com")
    h_b = _auth_headers(test_client, "sched_b@example.com")

    bad_month = test_client.post(
        "/api/v1/scheduler/run",
        headers=h_a,
        json={"month": "2099-12"},
    )
    assert bad_month.status_code == 400

    run_a = test_client.post(
        "/api/v1/scheduler/run",
        headers=h_a,
        json={"month": "2026-10"},
    )
    assert run_a.status_code == 200
    job_id = run_a.json()["job"]["id"]

    assert test_client.get("/api/v1/scheduler/jobs", headers=h_b).json() == []
    assert test_client.get(f"/api/v1/scheduler/jobs/{job_id}", headers=h_b).status_code == 403
    assert test_client.post(f"/api/v1/scheduler/jobs/{job_id}/retry", headers=h_b).status_code == 403


def test_stage10_postgresql_persistence(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Stage 10 scheduler & job history against live PostgreSQL if reachable."""
    if not check_database_connection():
        pytest.skip("PostgreSQL not reachable")

    monkeypatch.setenv("REPORT_DIR", str(tmp_path / "pg_reports"))
    monkeypatch.setenv("QR_DIR", str(tmp_path / "pg_qr"))
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    get_settings.cache_clear()
    app.dependency_overrides.clear()

    email = f"pg_stage10_{uuid.uuid4().hex[:8]}@example.com"
    with TestClient(app) as live_client:
        reg = live_client.post(
            "/api/v1/auth/register",
            json={"email": email, "full_name": "PG Stage10", "password": "Password123!"},
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        live_client.post(
            "/api/v1/transactions/manual",
            headers=headers,
            json={
                "transaction_date": "2026-11-10T10:00:00Z",
                "description": "PG Nov Bill",
                "debit": "500.00",
                "category": "Bills & Utilities",
            },
        )

        run_res = live_client.post(
            "/api/v1/scheduler/run",
            headers=headers,
            json={"month": "2026-11"},
        )
        assert run_res.status_code == 200
        assert run_res.json()["outcome"] == "completed"

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None:
            db.delete(user)
            db.commit()
    get_settings.cache_clear()
