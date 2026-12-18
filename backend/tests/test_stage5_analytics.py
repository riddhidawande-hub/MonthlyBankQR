"""Stage 5 tests: overview analytics, MoM comparisons, elapsed periods, zero income, empty months, isolation, and PostgreSQL."""

from datetime import datetime, timezone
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
from app.models.user import User
from app.services.analytics import compute_overview_analytics
from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """TestClient backed by isolated in-memory SQLite."""
    monkeypatch.setenv("SECRET_KEY", "stage5-test-ephemeral-signing-key-32b!")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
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
        json={"email": email, "full_name": "Analytics User", "password": "Password123!"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_overview_calculations_comparisons_refunds_transfers_and_deleted(
    client,
) -> None:
    """Verify Stage 5 summary, MoM comparison, category diffs, refunds, transfers, and soft-delete exclusion."""
    test_client, _ = client
    headers = _auth_headers(test_client, "ana@example.com")

    csv_data = (
        "Date,Description,Debit,Credit,Balance,Reference ID\n"
        "2026-11-02,Salary Nov,,70000.00,120000.00,NOV1\n"
        "2026-11-05,Swiggy Nov,1000.00,,119000.00,NOV2\n"
        "2026-11-25,Amazon Nov,2000.00,,117000.00,NOV3\n"
        "2026-12-01,Salary Dec,,80000.00,197000.00,DEC1\n"
        "2026-12-03,Swiggy Dec,1500.00,,195500.00,DEC2\n"
        "2026-12-04,Amazon Dec,4000.00,,191500.00,DEC3\n"
        "2026-12-05,Amazon Refund,,500.00,192000.00,DEC4\n"
        "2026-12-06,Self Transfer Own Account,15000.00,,177000.00,DEC5\n"
    ).encode("utf-8")

    up = test_client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": ("multi.csv", csv_data, "text/csv")},
    )
    assert up.status_code == 201
    test_client.post(
        f"/api/v1/statements/{up.json()['statement_id']}/confirm",
        headers=headers,
        json={"rows": up.json()["preview_rows"]},
    )

    # Soft delete Amazon Dec (4000) -> wait, let's verify active first, then soft delete Swiggy Dec
    res = test_client.get("/api/v1/analytics/overview?month=2026-12", headers=headers)
    assert res.status_code == 200
    body = res.json()

    assert body["selected_month"] == "2026-12"
    assert body["previous_month"] == "2026-11"
    # Dec Income: 80000 (excludes 500 refund & 15000 transfer)
    assert body["summary"]["total_income"] == 80000.0
    # Dec Expenses: (1500 + 4000) - 500 refund = 5000
    assert body["summary"]["total_expenses"] == 5000.0
    assert body["summary"]["net_savings"] == 75000.0
    assert body["summary"]["savings_percentage"] == 93.75
    assert body["summary"]["refunds_total"] == 500.0
    assert body["summary"]["transfers_total"] == 15000.0
    assert body["summary"]["closing_balance"] == 177000.0
    assert body["summary"]["highest_expense_category"] == "Shopping"
    assert len(body["six_month_series"]) == 6
    assert len(body["latest_transactions"]) == 5

    # MoM comparison vs Nov (income 70000, expense 3000)
    assert body["comparison"]["previous_income"] == 70000.0
    assert body["comparison"]["previous_expenses"] == 3000.0

    # Soft delete DEC2 (Swiggy Dec 1500) and verify exclusion
    swiggy_id = [
        t["id"] for t in body["latest_transactions"] if "Swiggy Dec" in t["description"]
    ][0]
    assert test_client.delete(f"/api/v1/transactions/{swiggy_id}", headers=headers).status_code == 200

    after_del = test_client.get(
        "/api/v1/analytics/overview?month=2026-12", headers=headers
    ).json()
    assert after_del["summary"]["total_expenses"] == 3500.0
    assert after_del["summary"]["transaction_count"] == 4


def test_elapsed_period_comparison_for_incomplete_month(client) -> None:
    """Equivalent elapsed-days comparison compares day 1..D of current vs previous month."""
    test_client, SessionCls = client
    headers = _auth_headers(test_client, "elapsed@example.com")

    for dt, desc, amt, is_credit in [
        ("2026-11-03T10:00:00Z", "Nov Early Expense", "500.00", False),
        ("2026-11-25T10:00:00Z", "Nov Late Expense", "9500.00", False),
        ("2026-12-03T10:00:00Z", "Dec Early Expense", "750.00", False),
    ]:
        payload = {
            "transaction_date": dt,
            "description": desc,
            "category": "Shopping",
        }
        payload["credit" if is_credit else "debit"] = amt
        assert (
            test_client.post(
                "/api/v1/transactions/manual", headers=headers, json=payload
            ).status_code
            == 201
        )

    with SessionCls() as db:
        user = db.scalar(select(User).where(User.email == "elapsed@example.com"))
        assert user is not None
        ref_now = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
        result = compute_overview_analytics(
            db, user.id, month_str="2026-12", reference_now=ref_now
        )
        assert result["is_incomplete_month"] is True
        assert result["elapsed_days"] == 7
        # Full Nov expense is 10000, but first 7 days of Nov is only 500
        assert result["comparison"]["previous_expenses"] == 10000.0
        assert result["elapsed_comparison"]["previous_expenses"] == 500.0
        assert result["elapsed_comparison"]["current_expenses"] == 750.0


def test_zero_income_empty_month_and_user_isolation(client) -> None:
    """Zero income avoids division by zero, empty months return zeros, and User B is isolated."""
    test_client, _ = client
    h_a = _auth_headers(test_client, "zero_a@example.com")
    h_b = _auth_headers(test_client, "zero_b@example.com")

    # User A has an expense with zero income and no balance
    test_client.post(
        "/api/v1/transactions/manual",
        headers=h_a,
        json={
            "transaction_date": "2026-12-05T00:00:00Z",
            "description": "Pharmacy",
            "debit": "400.00",
            "category": "Healthcare",
        },
    )

    res_a = test_client.get(
        "/api/v1/analytics/overview?month=2026-12", headers=h_a
    ).json()
    assert res_a["summary"]["total_income"] == 0.0
    assert res_a["summary"]["total_expenses"] == 400.0
    assert res_a["summary"]["savings_percentage"] is None
    assert res_a["summary"]["closing_balance"] is None

    # Empty month for User A
    empty_a = test_client.get(
        "/api/v1/analytics/overview?month=2025-01", headers=h_a
    ).json()
    assert empty_a["summary"]["transaction_count"] == 0
    assert empty_a["summary"]["total_expenses"] == 0.0

    # User B sees zero of User A's data
    res_b = test_client.get(
        "/api/v1/analytics/overview?month=2026-12", headers=h_b
    ).json()
    assert res_b["summary"]["transaction_count"] == 0
    assert res_b["latest_transactions"] == []


def test_stage5_postgresql_persistence() -> None:
    """Verify Stage 5 overview analytics endpoint against live PostgreSQL."""
    if not check_database_connection():
        pytest.skip("PostgreSQL not reachable")

    app.dependency_overrides.clear()
    email = f"pg_stage5_{uuid.uuid4().hex[:8]}@example.com"
    with TestClient(app) as live_client:
        reg = live_client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "full_name": "PG Stage5",
                "password": "Password123!",
            },
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        live_client.post(
            "/api/v1/transactions/manual",
            headers=headers,
            json={
                "transaction_date": "2026-12-05T00:00:00Z",
                "description": "Salary",
                "credit": "50000.00",
                "balance": "50000.00",
                "category": "Salary & Income",
            },
        )
        live_client.post(
            "/api/v1/transactions/manual",
            headers=headers,
            json={
                "transaction_date": "2026-12-06T00:00:00Z",
                "description": "Rent",
                "debit": "15000.00",
                "balance": "35000.00",
                "category": "Rent & Housing",
            },
        )

        overview = live_client.get(
            "/api/v1/analytics/overview?month=2026-12", headers=headers
        )
        assert overview.status_code == 200
        data = overview.json()
        assert data["summary"]["total_income"] == 50000.0
        assert data["summary"]["total_expenses"] == 15000.0
        assert data["summary"]["net_savings"] == 35000.0
        assert data["summary"]["closing_balance"] == 35000.0

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None:
            db.delete(user)
            db.commit()
