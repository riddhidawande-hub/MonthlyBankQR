"""Stage 18 tests: dashboard filters, daily expenditure series, Savings Goals CRUD, empty states, and user isolation."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_db
import app.models  # noqa: F401
from app.models.transaction import Transaction
from app.models.user import User
from app.main import app


@pytest.fixture()
def s18_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SECRET_KEY", "stage18-test-ephemeral-signing-key-32b!")
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    get_settings.cache_clear()

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSession
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    get_settings.cache_clear()


def _auth(client: TestClient, email: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Dash User", "password": "StrongPassword123!"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_dashboard_filters_daily_series_and_empty_state(s18_client) -> None:
    client, TestingSession = s18_client
    h_a = _auth(client, "dash18_a@example.com")

    # Empty state handled gracefully
    empty = client.get("/api/v1/analytics/overview?month=2026-07", headers=h_a)
    assert empty.status_code == 200
    assert empty.json()["summary"]["total_expenses"] == 0.0
    assert empty.json()["daily_series"] == []

    with TestingSession() as db:
        user_a = db.scalar(select(User).where(User.email == "dash18_a@example.com"))
        assert user_a is not None
        db.add_all(
            [
                Transaction(
                    user_id=user_a.id,
                    transaction_date=date(2026, 7, 2),
                    description="Bank Swiggy",
                    amount=Decimal("400.00"),
                    transaction_type="debit",
                    category="Food & Dining",
                    source_origin="statement_upload",
                    is_reconciled_duplicate=False,
                ),
                Transaction(
                    user_id=user_a.id,
                    transaction_date=date(2026, 7, 5),
                    description="GPay Uber",
                    amount=Decimal("250.00"),
                    transaction_type="debit",
                    category="Transport",
                    source_origin="gpay_export",
                    is_reconciled_duplicate=False,
                ),
                Transaction(
                    user_id=user_a.id,
                    transaction_date=date(2026, 7, 5),
                    description="Dup Uber",
                    amount=Decimal("250.00"),
                    transaction_type="debit",
                    category="Transport",
                    source_origin="statement_upload",
                    is_reconciled_duplicate=True,
                ),
            ]
        )
        db.commit()

    ov_all = client.get("/api/v1/analytics/overview?month=2026-07", headers=h_a).json()
    assert ov_all["summary"]["total_expenses"] == 650.0
    assert len(ov_all["daily_series"]) == 2

    # Category filter
    ov_cat = client.get(
        "/api/v1/analytics/overview?month=2026-07&category=Transport", headers=h_a
    ).json()
    assert ov_cat["summary"]["total_expenses"] == 250.0

    # Source origin filter
    ov_src = client.get(
        "/api/v1/analytics/overview?month=2026-07&source_origin=gpay_export", headers=h_a
    ).json()
    assert ov_src["summary"]["total_expenses"] == 250.0

    # Custom date range filter
    ov_rng = client.get(
        "/api/v1/analytics/overview?month=2026-07&date_from=2026-07-01&date_to=2026-07-03",
        headers=h_a,
    ).json()
    assert ov_rng["summary"]["total_expenses"] == 400.0


def test_savings_goals_crud_validation_and_idor(s18_client) -> None:
    client, _ = s18_client
    h_a = _auth(client, "goal18_a@example.com")
    h_b = _auth(client, "goal18_b@example.com")

    # Invalid target rejected
    assert (
        client.post(
            "/api/v1/goals",
            headers=h_a,
            json={"title": "Invalid", "target_amount": 0},
        ).status_code
        == 422
    )

    # Create
    create_res = client.post(
        "/api/v1/goals",
        headers=h_a,
        json={
            "title": "Emergency Fund",
            "target_amount": 50000.00,
            "saved_amount": 12500.00,
            "target_date": "2026-12-31",
        },
    )
    assert create_res.status_code == 201
    goal_id = create_res.json()["id"]
    assert create_res.json()["progress_pct"] == 25.0

    # List isolated
    assert len(client.get("/api/v1/goals", headers=h_a).json()) == 1
    assert client.get("/api/v1/goals", headers=h_b).json() == []

    # IDOR blocked
    assert (
        client.patch(
            f"/api/v1/goals/{goal_id}",
            headers=h_b,
            json={"saved_amount": 40000.00},
        ).status_code
        == 403
    )
    assert client.delete(f"/api/v1/goals/{goal_id}", headers=h_b).status_code == 403

    # Update & Delete
    upd = client.patch(
        f"/api/v1/goals/{goal_id}",
        headers=h_a,
        json={"saved_amount": 25000.00},
    )
    assert upd.status_code == 200
    assert upd.json()["progress_pct"] == 50.0

    assert client.delete(f"/api/v1/goals/{goal_id}", headers=h_a).status_code == 204
    assert client.get("/api/v1/goals", headers=h_a).json() == []
