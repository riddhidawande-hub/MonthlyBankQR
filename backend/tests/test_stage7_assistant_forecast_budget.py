"""Stage 7 tests: AI assistant grounding, LLM fallback, forecasting, evaluation, budgets, alerts, isolation, and PostgreSQL."""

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
from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """TestClient backed by isolated SQLite DB."""
    monkeypatch.setenv("SECRET_KEY", "stage7-test-ephemeral-signing-key-32b!")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("MODEL_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("LLM_PROVIDER", "")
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
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    get_settings.cache_clear()


def _auth_headers(client: TestClient, email: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Stage7 User", "password": "Password123!"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _seed_multi_month_history(client: TestClient, headers: dict[str, str]) -> None:
    rows = [
        ("2026-08-05T10:00:00Z", "Swiggy Aug", "Swiggy", "2000.00", None, "Food & Dining"),
        ("2026-09-05T10:00:00Z", "Swiggy Sep", "Swiggy", "2200.00", None, "Food & Dining"),
        ("2026-10-05T10:00:00Z", "Swiggy Oct", "Swiggy", "2400.00", None, "Food & Dining"),
        ("2026-11-05T10:00:00Z", "Swiggy Nov", "Swiggy", "2600.00", None, "Food & Dining"),
        ("2026-11-01T10:00:00Z", "Salary Nov", None, None, "60000.00", "Salary & Income"),
        ("2026-12-01T10:00:00Z", "Salary Dec", None, None, "65000.00", "Salary & Income"),
        ("2026-12-03T10:00:00Z", "Swiggy Dec", "Swiggy", "2800.00", None, "Food & Dining"),
        ("2026-12-04T10:00:00Z", "Amazon Dec", "Amazon", "4200.00", None, "Shopping"),
    ]
    for dt, desc, merch, deb, cred, cat in rows:
        payload = {
            "transaction_date": dt,
            "description": desc,
            "merchant_name": merch,
            "category": cat,
        }
        if deb:
            payload["debit"] = deb
        if cred:
            payload["credit"] = cred
        assert (
            client.post("/api/v1/transactions/manual", headers=headers, json=payload).status_code
            == 201
        )


def test_forecasting_evaluation_and_insufficient_history(client: TestClient) -> None:
    """Verify insufficient history handling and 4-month walk-forward evaluation."""
    headers = _auth_headers(client, "fc@example.com")

    empty_fc = client.get("/api/v1/forecasts/spending?month=2026-12", headers=headers).json()
    assert empty_fc["status"] == "Insufficient History"
    assert empty_fc["predicted_month_end_expenses"] is None

    _seed_multi_month_history(client, headers)

    fc = client.get("/api/v1/forecasts/spending?month=2026-12", headers=headers).json()
    assert fc["status"] == "Ready"
    assert fc["actual_expenses"] == 7000.0
    assert fc["predicted_month_end_expenses"] >= 7000.0
    assert fc["evaluation"]["evaluated"] is True
    assert "moving_average" in fc["evaluation"]["methods"]
    assert "exponential_smoothing" in fc["evaluation"]["methods"]
    assert "linear_regression" in fc["evaluation"]["methods"]


def test_budgets_alerts_recommendations_and_isolation(client: TestClient) -> None:
    """Verify overall/category budgets, approaching/exceeded alerts, recommendations, and isolation."""
    h_a = _auth_headers(client, "b_a@example.com")
    h_b = _auth_headers(client, "b_b@example.com")
    _seed_multi_month_history(client, h_a)

    # Food & Dining actual is 2800 -> limit 2500 => exceeded
    b_food = client.post(
        "/api/v1/budgets",
        headers=h_a,
        json={
            "category": "Food & Dining",
            "monthly_limit": "2500.00",
            "alert_threshold_pct": 80,
            "month_year": "2026-12",
        },
    )
    assert b_food.status_code == 201
    assert b_food.json()["status"] == "exceeded"

    # Overall actual is 7000 -> limit 8000 (87.5%) => approaching
    b_all = client.post(
        "/api/v1/budgets",
        headers=h_a,
        json={
            "category": "Overall",
            "monthly_limit": "8000.00",
            "alert_threshold_pct": 80,
            "month_year": "2026-12",
        },
    )
    assert b_all.status_code == 201
    assert b_all.json()["status"] == "approaching"

    overview = client.get("/api/v1/budgets?month=2026-12", headers=h_a).json()
    assert len(overview["alerts"]) == 2

    recs = client.get("/api/v1/budgets/recommendations?month=2026-12", headers=h_a).json()
    assert len(recs["recommendations"]) >= 2

    # User B cannot see or delete User A's budget
    assert client.get("/api/v1/budgets?month=2026-12", headers=h_b).json()["budgets"] == []
    assert (
        client.delete(f"/api/v1/budgets/{b_food.json()['id']}", headers=h_b).status_code
        == 403
    )


def test_assistant_grounding_llm_fallback_zero_income_and_isolation(
    client: TestClient,
) -> None:
    """Verify assistant grounds answers in real records, handles LLM fallback, zero income, and isolates history."""
    h_a = _auth_headers(client, "asst_a@example.com")
    h_b = _auth_headers(client, "asst_b@example.com")

    # Empty history
    empty_ans = client.post(
        "/api/v1/assistant/ask",
        headers=h_a,
        json={"question": "How much did I spend?", "month": "2026-12"},
    ).json()
    assert "No active transactions" in empty_ans["answer"]

    # Zero income scenario
    client.post(
        "/api/v1/transactions/manual",
        headers=h_a,
        json={
            "transaction_date": "2026-12-05T10:00:00Z",
            "description": "Apollo Pharmacy",
            "merchant_name": "Apollo",
            "debit": "500.00",
            "category": "Healthcare",
        },
    )
    zero_inc = client.post(
        "/api/v1/assistant/ask",
        headers=h_a,
        json={
            "question": "What are my savings?",
            "month": "2026-12",
            "allow_external_llm": True,  # No API key configured -> safe fallback
        },
    ).json()
    assert zero_inc["llm_used"] is False
    assert "500.00" in zero_inc["answer"]

    # Follow-up question & history isolation
    hist_a = client.get("/api/v1/assistant/history", headers=h_a).json()
    assert len(hist_a) == 4  # 2 user + 2 assistant
    assert client.get("/api/v1/assistant/history", headers=h_b).json() == []


def test_stage7_postgresql_persistence() -> None:
    """Verify Stage 7 assistant, forecast, and budget persistence on live PostgreSQL."""
    if not check_database_connection():
        pytest.skip("PostgreSQL not reachable")

    app.dependency_overrides.clear()
    email = f"pg_stage7_{uuid.uuid4().hex[:8]}@example.com"
    with TestClient(app) as live_client:
        reg = live_client.post(
            "/api/v1/auth/register",
            json={"email": email, "full_name": "PG Stage7", "password": "Password123!"},
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        live_client.post(
            "/api/v1/transactions/manual",
            headers=headers,
            json={
                "transaction_date": "2026-12-05T10:00:00Z",
                "description": "Grocery",
                "debit": "1200.00",
                "category": "Food & Dining",
            },
        )
        b = live_client.post(
            "/api/v1/budgets",
            headers=headers,
            json={
                "category": "Food & Dining",
                "monthly_limit": "2000.00",
                "month_year": "2026-12",
            },
        )
        assert b.status_code == 201

        ans = live_client.post(
            "/api/v1/assistant/ask",
            headers=headers,
            json={"question": "How are my budgets doing?", "month": "2026-12"},
        )
        assert ans.status_code == 200
        assert "1,200.00" in ans.json()["answer"]

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None:
            db.delete(user)
            db.commit()
