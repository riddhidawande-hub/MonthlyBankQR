"""Stage 14 tests: AI Model Testing & Evaluation Lab endpoints and isolation."""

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
from app.ml.synthetic_benchmark import SYNTHETIC_TRANSACTIONS
from app.models.transaction import Transaction
from app.models.user import User
from app.main import app


@pytest.fixture()
def lab_client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SECRET_KEY", "stage14-test-ephemeral-signing-key-32b!")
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


def _register_and_headers(client: TestClient, email: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Lab Demo User", "password": "StrongPassword123!"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_ai_lab_requires_authentication(lab_client) -> None:
    client, _ = lab_client
    assert client.get("/api/v1/ai-lab/overview").status_code == 401


def test_ai_lab_overview_and_untrained_categorizer_fallback(lab_client) -> None:
    client, _ = lab_client
    headers = _register_and_headers(client, "lab_untrained@example.com")

    ov = client.get("/api/v1/ai-lab/overview", headers=headers)
    assert ov.status_code == 200
    models = ov.json()["models"]
    assert len(models) == 4
    assert {m["id"] for m in models} == {
        "categorization",
        "anomaly_detection",
        "forecasting",
        "assistant",
    }

    samples = [
        ("UPI/ZOMATO/Dinner Order", 485, "Food & Dining"),
        ("UPI/UBER/Airport Cab Ride", 620, "Transport"),
        ("POS/AMAZON/Electronics Purchase", 2499, "Shopping"),
        ("NETFLIX/Monthly Streaming Plan", 649, "Entertainment"),
        ("UPI/UNIVERSITY/College Tuition Fees", 25000, "Education"),
    ]
    for desc, amt, expected_cat in samples:
        res = client.post(
            "/api/v1/ai-lab/categorizer/test",
            headers=headers,
            json={"description": desc, "amount": amt},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["predicted_category"] == expected_cat
        assert body["fallback_used"] is True
        assert body["model_confidence"] is None


def test_ai_lab_trained_categorizer_and_lock_preservation(lab_client) -> None:
    client, TestingSession = lab_client
    headers = _register_and_headers(client, "lab_trained@example.com")

    with TestingSession() as db:
        user = db.scalar(select(User).where(User.email == "lab_trained@example.com"))
        assert user is not None
        for idx, (desc, merch, ttype, cat) in enumerate(SYNTHETIC_TRANSACTIONS):
            db.add(
                Transaction(
                    user_id=user.id,
                    transaction_date=date(2026, 1, (idx % 28) + 1),
                    description=desc,
                    merchant_name=merch,
                    amount=Decimal("250.00"),
                    transaction_type=ttype,
                    transaction_nature="standard",
                    category=cat,
                    is_category_locked=False,
                )
            )
        locked = Transaction(
            user_id=user.id,
            transaction_date=date(2026, 1, 20),
            description="UPI/ZOMATO/Dinner Order",
            merchant_name="Zomato",
            amount=Decimal("450.00"),
            transaction_type="debit",
            transaction_nature="standard",
            category="Education",
            is_category_locked=True,
        )
        db.add(locked)
        db.commit()
        locked_id = locked.id

    train_res = client.post("/api/v1/insights/train", headers=headers)
    assert train_res.status_code == 200
    assert train_res.json()["status"] == "Trained"

    pred_res = client.post(
        "/api/v1/ai-lab/categorizer/test",
        headers=headers,
        json={"description": "UPI ZOMATO ORDER LUNCH", "amount": 400},
    )
    assert pred_res.status_code == 200
    pred_body = pred_res.json()
    assert pred_body["model_confidence"] is not None
    assert isinstance(pred_body["alternatives"], list)

    apply_res = client.post("/api/v1/insights/predict/apply", headers=headers)
    assert apply_res.status_code == 200
    assert apply_res.json()["preserved_locked"] == 1

    with TestingSession() as db:
        refreshed = db.get(Transaction, locked_id)
        assert refreshed is not None
        assert refreshed.category == "Education"


def test_ai_lab_synthetic_benchmark_anomaly_and_forecast(lab_client) -> None:
    client, _ = lab_client
    headers = _register_and_headers(client, "lab_eval@example.com")

    bm = client.get("/api/v1/ai-lab/synthetic-benchmark", headers=headers)
    assert bm.status_code == 200
    bm_body = bm.json()
    assert bm_body["benchmark"]["is_synthetic_benchmark"] is True
    assert bm_body["benchmark"]["data_leakage_overlap_count"] == 0
    assert bm_body["improvement_report"]["auto_replaced"] is False

    anom = client.post("/api/v1/ai-lab/anomaly/test", headers=headers, json={"samples": []})
    assert anom.status_code == 200
    anom_body = anom.json()
    assert anom_body["is_synthetic"] is True
    assert "not confirmed fraud" in anom_body["fraud_disclaimer"].lower()
    assert anom_body["flagged_count"] >= 1

    fc = client.get("/api/v1/ai-lab/forecast/test?mode=synthetic", headers=headers)
    assert fc.status_code == 200
    fc_body = fc.json()
    assert fc_body["is_synthetic"] is True
    assert fc_body["evaluation"]["evaluated"] is True
    assert set(fc_body["evaluation"]["methods"].keys()) == {
        "moving_average",
        "exponential_smoothing",
        "linear_regression",
    }
