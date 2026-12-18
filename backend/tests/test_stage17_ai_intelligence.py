"""Stage 17 tests: recurring expenses, forecast confidence intervals, saving recommendations, assistant queries, and isolation."""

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
def s17_client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SECRET_KEY", "stage17-test-ephemeral-signing-key-32b!")
    monkeypatch.setenv("MODEL_DIR", str(tmp_path / "models"))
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
        json={"email": email, "full_name": "AI User", "password": "StrongPassword123!"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_recurring_forecast_ci_recommendations_assistant_and_isolation(s17_client) -> None:
    client, TestingSession = s17_client
    h_a = _auth(client, "ai17_a@example.com")
    h_b = _auth(client, "ai17_b@example.com")

    # Insufficient data check for User B
    rec_b = client.get("/api/v1/insights/recurring", headers=h_b).json()
    assert rec_b["count"] == 0
    fc_b = client.get("/api/v1/forecasts/spending?month=2026-06", headers=h_b).json()
    assert fc_b["status"] == "Insufficient History"
    assert fc_b["next_month_confidence_interval"] is None

    # Seed 4 historical months + current month for User A (including a reconciled duplicate to verify exclusion)
    with TestingSession() as db:
        user_a = db.scalar(select(User).where(User.email == "ai17_a@example.com"))
        assert user_a is not None
        monthly_rows = [
            (date(2026, 2, 10), "NETFLIX/Monthly", "Netflix", "649.00", "Entertainment", "debit", False),
            (date(2026, 2, 12), "UPI/SWIGGY/Lunch", "Swiggy", "1200.00", "Food & Dining", "debit", False),
            (date(2026, 3, 10), "NETFLIX/Monthly", "Netflix", "649.00", "Entertainment", "debit", False),
            (date(2026, 3, 14), "UPI/SWIGGY/Lunch", "Swiggy", "1500.00", "Food & Dining", "debit", False),
            (date(2026, 4, 10), "NETFLIX/Monthly", "Netflix", "649.00", "Entertainment", "debit", False),
            (date(2026, 4, 15), "UPI/SWIGGY/Lunch", "Swiggy", "1800.00", "Food & Dining", "debit", False),
            (date(2026, 5, 10), "NETFLIX/Monthly", "Netflix", "649.00", "Entertainment", "debit", False),
            (date(2026, 5, 16), "UPI/SWIGGY/Lunch", "Swiggy", "2100.00", "Food & Dining", "debit", False),
            (date(2026, 6, 1), "NEFT/SALARY", "Employer", "50000.00", "Salary & Income", "credit", False),
            (date(2026, 6, 10), "NETFLIX/Monthly", "Netflix", "649.00", "Entertainment", "debit", False),
            (date(2026, 6, 12), "UPI/SWIGGY/Dinner", "Swiggy", "3200.00", "Food & Dining", "debit", False),
            # Reconciled duplicate must be excluded from analytics, recurring, and forecasts
            (date(2026, 6, 12), "PhonePe Swiggy Dup", "Swiggy", "3200.00", "Food & Dining", "debit", True),
        ]
        for dt, desc, merch, amt, cat, ttype, is_dup in monthly_rows:
            db.add(
                Transaction(
                    user_id=user_a.id,
                    transaction_date=dt,
                    description=desc,
                    merchant_name=merch,
                    amount=Decimal(amt),
                    transaction_type=ttype,
                    category=cat,
                    is_reconciled_duplicate=is_dup,
                )
            )
        db.commit()

    # 1. Recurring expenses detected accurately (Netflix 649 across 5 months)
    rec_a = client.get("/api/v1/insights/recurring", headers=h_a).json()
    assert rec_a["count"] >= 1
    assert any(r["merchant"] == "Netflix" and r["average_amount"] == 649.0 for r in rec_a["recurring_expenses"])

    # 2. Forecast includes statistically justified 95% CI
    fc_a = client.get("/api/v1/forecasts/spending?month=2026-06", headers=h_a).json()
    assert fc_a["status"] == "Ready"
    ci = fc_a["next_month_confidence_interval"]
    assert ci is not None
    assert ci["confidence_level"] == 0.95
    assert ci["lower"] <= fc_a["predicted_next_month_expenses"] <= ci["upper"]

    # 3. Smart saving recommendations include suggested_limit & estimated_monthly_savings
    recs = client.get("/api/v1/budgets/recommendations?month=2026-06", headers=h_a).json()
    assert any("suggested_limit" in r and r.get("estimated_monthly_savings", 0) > 0 for r in recs["recommendations"])

    # 4. AI Assistant answers recurring expenses & monthly spend grounded in records
    ask_rec = client.post(
        "/api/v1/assistant/ask",
        headers=h_a,
        json={"question": "What are my recurring expenses?", "month": "2026-06"},
    )
    assert ask_rec.status_code == 200
    assert "Netflix" in ask_rec.json()["answer"]

    ask_spend = client.post(
        "/api/v1/assistant/ask",
        headers=h_a,
        json={"question": "How much did I spend this month?", "month": "2026-06"},
    )
    assert ask_spend.status_code == 200
    # 649 + 3200 = 3,849.00 (reconciled duplicate 3200 excluded)
    assert "3,849.00" in ask_spend.json()["answer"]

    # User B remains isolated
    assert client.get("/api/v1/insights/recurring", headers=h_b).json()["count"] == 0
