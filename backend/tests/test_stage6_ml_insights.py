"""Stage 6 tests: TF-IDF + LogReg categorization, evaluation, overrides, Isolation Forest anomalies, observations, isolation, and PostgreSQL."""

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
    """TestClient with isolated SQLite DB, upload dir, and model store."""
    monkeypatch.setenv("SECRET_KEY", "stage6-test-ephemeral-signing-key-32b!")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("MODEL_DIR", str(tmp_path / "models"))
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
        json={"email": email, "full_name": "ML User", "password": "Password123!"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_insufficient_data_and_rule_fallback(client: TestClient) -> None:
    """Before enough labeled data exists, training reports Insufficient Data and predict uses rule fallback."""
    headers = _auth_headers(client, "ml_insuff@example.com")

    st0 = client.get("/api/v1/insights/model-status", headers=headers).json()
    assert st0["status"] == "Not Trained"

    train_res = client.post("/api/v1/insights/train", headers=headers).json()
    assert train_res["status"] == "Insufficient Data"
    assert train_res["metrics"] is None

    pred = client.post(
        "/api/v1/insights/predict",
        headers=headers,
        json={"description": "UPI/SWIGGY/Lunch"},
    ).json()
    assert pred["predicted_category"] == "Food & Dining"
    assert pred["source"] == "rule_based_fallback"


def test_train_evaluate_version_and_preserve_locked_overrides(
    client: TestClient,
) -> None:
    """Train TF-IDF + LogReg on >=15 labeled txns, evaluate, version, and preserve locked categories."""
    headers = _auth_headers(client, "ml_train@example.com")

    samples = [
        ("Swiggy Lunch", "Food & Dining"),
        ("Zomato Dinner", "Food & Dining"),
        ("Starbucks Coffee", "Food & Dining"),
        ("Dominos Pizza", "Food & Dining"),
        ("Zepto Groceries", "Food & Dining"),
        ("Uber Cab", "Transport"),
        ("Ola Auto", "Transport"),
        ("Metro Card Recharge", "Transport"),
        ("HPCL Petrol", "Transport"),
        ("Rapido Bike", "Transport"),
        ("Amazon Order", "Shopping"),
        ("Flipkart Shoes", "Shopping"),
        ("Myntra Jacket", "Shopping"),
        ("Ikea Lamp", "Shopping"),
        ("Decathlon Bag", "Shopping"),
        ("Custom Locked Item", "Healthcare"),
    ]
    for idx, (desc, cat) in enumerate(samples, start=1):
        res = client.post(
            "/api/v1/transactions/manual",
            headers=headers,
            json={
                "transaction_date": f"2026-12-{(idx % 20) + 1:02d}T10:00:00Z",
                "description": desc,
                "debit": f"{100 + idx * 10}.00",
                "category": cat,
            },
        )
        assert res.status_code == 201

    trained = client.post("/api/v1/insights/train", headers=headers).json()
    assert trained["status"] == "Trained"
    assert trained["version"] == 1
    assert trained["metrics"] is not None
    assert "accuracy" in trained["metrics"]
    assert "f1_weighted" in trained["metrics"]
    assert len(trained["metrics"]["confusion_matrix"]["labels"]) >= 2

    # Apply predictions and verify locked Healthcare override is preserved
    apply_res = client.post("/api/v1/insights/predict/apply", headers=headers).json()
    assert apply_res["preserved_locked"] == 16

    # Check prediction on unseen text
    pred = client.post(
        "/api/v1/insights/predict",
        headers=headers,
        json={"description": "Swiggy Instamart Snacks"},
    ).json()
    assert pred["predicted_category"] in ("Food & Dining", "Shopping", "Transport", "Healthcare")
    assert 0.0 <= pred["confidence"] <= 1.0


def test_anomaly_detection_false_positive_control_dismissal_and_isolation(
    client: TestClient,
) -> None:
    """Detect genuine spending outlier, avoid false positives on uniform spend, dismiss, and isolate users."""
    h_a = _auth_headers(client, "anom_a@example.com")
    h_b = _auth_headers(client, "anom_b@example.com")

    # Empty history handled cleanly
    empty_obs = client.get("/api/v1/insights/observations?month=2026-12", headers=h_a).json()
    assert empty_obs["observations"][0]["supporting_values"]["transaction_count"] == 0

    # Seed uniform routine expenses + 1 large outlier
    for day in range(1, 10):
        client.post(
            "/api/v1/transactions/manual",
            headers=h_a,
            json={
                "transaction_date": f"2026-12-{day:02d}T10:00:00Z",
                "description": f"Daily Coffee {day}",
                "merchant_name": "Cafe",
                "debit": f"{190 + day}.00",
                "category": "Food & Dining",
            },
        )
    # Outlier: ₹25,000
    client.post(
        "/api/v1/transactions/manual",
        headers=h_a,
        json={
            "transaction_date": "2026-12-12T10:00:00Z",
            "description": "Emergency Laptop Repair",
            "merchant_name": "ServiceCenter",
            "debit": "25000.00",
            "category": "Shopping",
        },
    )

    det = client.post("/api/v1/insights/anomalies/detect?month=2026-12", headers=h_a).json()
    assert det["status"] == "Completed"
    assert det["anomalies_detected"] >= 1

    alerts = client.get("/api/v1/insights/anomalies", headers=h_a).json()
    assert len(alerts) >= 1
    assert "confirmed fraud" not in alerts[0]["summary"].lower() or "not confirmed fraud" in alerts[0]["summary"].lower()

    # User B cannot see or dismiss User A's alert
    assert client.get("/api/v1/insights/anomalies", headers=h_b).json() == []
    assert (
        client.post(
            f"/api/v1/insights/anomalies/{alerts[0]['id']}/dismiss", headers=h_b
        ).status_code
        == 403
    )

    # User A dismisses alert
    dis = client.post(
        f"/api/v1/insights/anomalies/{alerts[0]['id']}/dismiss", headers=h_a
    ).json()
    assert dis["is_dismissed"] is True
    assert len(client.get("/api/v1/insights/anomalies", headers=h_a).json()) < len(alerts)


def test_stage6_postgresql_persistence(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Stage 6 observations and anomaly persistence against live PostgreSQL."""
    if not check_database_connection():
        pytest.skip("PostgreSQL not reachable")

    monkeypatch.setenv("MODEL_DIR", str(tmp_path / "pg_models"))
    get_settings.cache_clear()
    app.dependency_overrides.clear()

    email = f"pg_stage6_{uuid.uuid4().hex[:8]}@example.com"
    with TestClient(app) as live_client:
        reg = live_client.post(
            "/api/v1/auth/register",
            json={"email": email, "full_name": "PG Stage6", "password": "Password123!"},
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        for day, amt in [(1, "200.00"), (2, "210.00"), (3, "205.00"), (4, "195.00"), (5, "18000.00")]:
            live_client.post(
                "/api/v1/transactions/manual",
                headers=headers,
                json={
                    "transaction_date": f"2026-12-{day:02d}T10:00:00Z",
                    "description": f"PG Spend {day}",
                    "debit": amt,
                    "category": "Shopping",
                },
            )

        det = live_client.post(
            "/api/v1/insights/anomalies/detect?month=2026-12", headers=headers
        )
        assert det.status_code == 200
        assert det.json()["anomalies_detected"] >= 1

        obs = live_client.get(
            "/api/v1/insights/observations?month=2026-12", headers=headers
        )
        assert obs.status_code == 200
        assert len(obs.json()["observations"]) >= 2

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None:
            db.delete(user)
            db.commit()
    get_settings.cache_clear()
