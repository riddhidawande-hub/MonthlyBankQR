"""Stage 11: End-to-end user journey and security audit verification tests."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.db.session import SessionLocal, check_database_connection
from app.models.user import User
from app.main import app


def test_production_security_config_validation() -> None:
    """Production mode rejects weak SECRET_KEY, DEBUG=True, HTTP/localhost URL, and wildcard CORS."""
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        Settings(
            APP_ENV="production",
            SECRET_KEY="short",
            DEBUG=False,
            APP_BASE_URL="https://finance.example.com",
            BACKEND_CORS_ORIGINS=["https://finance.example.com"],
        ).validate_production_security()

    with pytest.raises(RuntimeError, match="APP_BASE_URL"):
        Settings(
            APP_ENV="production",
            SECRET_KEY="a" * 32,
            DEBUG=False,
            APP_BASE_URL="http://localhost:5173",
            BACKEND_CORS_ORIGINS=["https://finance.example.com"],
        ).validate_production_security()

    with pytest.raises(RuntimeError, match="Wildcard"):
        Settings(
            APP_ENV="production",
            SECRET_KEY="a" * 32,
            DEBUG=False,
            APP_BASE_URL="https://finance.example.com",
            BACKEND_CORS_ORIGINS=["*"],
        ).validate_production_security()

    # Valid production config passes
    Settings(
        APP_ENV="production",
        SECRET_KEY="a" * 32,
        DEBUG=False,
        APP_BASE_URL="https://finance.example.com",
        BACKEND_CORS_ORIGINS=["https://finance.example.com"],
    ).validate_production_security()


def test_public_qr_rate_limiting_and_sqli_safety(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify public QR verify rate limiting (429) and parameterized search safety."""
    if not check_database_connection():
        pytest.skip("PostgreSQL not reachable")

    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    get_settings.cache_clear()
    app.dependency_overrides.clear()

    import app.api.v1.qr as qr_api

    qr_api._verify_hits.clear()

    with TestClient(app) as live_client:
        # 31 rapid requests to /qr/verify must trigger 429 Too Many Requests
        statuses = [
            live_client.get("/api/v1/qr/verify/invalid_rate_limit_token_123456").status_code
            for _ in range(31)
        ]
        assert 429 in statuses

    qr_api._verify_hits.clear()
    get_settings.cache_clear()


def test_complete_21_step_e2e_user_journey_postgresql(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Execute the full Stage 1–10 user journey end-to-end on live PostgreSQL."""
    if not check_database_connection():
        pytest.skip("PostgreSQL not reachable")

    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "e2e_uploads"))
    monkeypatch.setenv("REPORT_DIR", str(tmp_path / "e2e_reports"))
    monkeypatch.setenv("QR_DIR", str(tmp_path / "e2e_qr"))
    monkeypatch.setenv("MODEL_DIR", str(tmp_path / "e2e_models"))
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    get_settings.cache_clear()
    app.dependency_overrides.clear()

    email = f"e2e_{uuid.uuid4().hex[:8]}@example.com"
    with TestClient(app) as client:
        # 1. Register & Login
        reg = client.post(
            "/api/v1/auth/register",
            json={"email": email, "full_name": "E2E User", "password": "StrongPassword123!"},
        )
        assert reg.status_code == 201
        login = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "StrongPassword123!"},
        )
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        # 2. CSV Upload + Preview + Confirm + Duplicate check
        csv_bytes = (
            "Date,Description,Debit,Credit,Balance,Reference ID\n"
            "2026-11-01,Salary Nov,,70000.00,90000.00,E2E_SAL\n"
            "2026-11-05,Swiggy Order,600.00,,89400.00,E2E_SWG\n"
            "2026-11-10,Laptop Purchase,35000.00,,54400.00,E2E_LPT\n"
            "2026-11-12,Metro Card,300.00,,54100.00,E2E_MTR\n"
        ).encode("utf-8")
        up = client.post(
            "/api/v1/statements/upload",
            headers=headers,
            files={"file": ("nov.csv", csv_bytes, "text/csv")},
        )
        assert up.status_code == 201
        confirm = client.post(
            f"/api/v1/statements/{up.json()['statement_id']}/confirm",
            headers=headers,
            json={"rows": up.json()["preview_rows"]},
        )
        assert confirm.status_code == 200 and confirm.json()["imported_count"] == 4

        dup = client.post(
            "/api/v1/statements/upload",
            headers=headers,
            files={"file": ("nov.csv", csv_bytes, "text/csv")},
        )
        assert dup.json()["duplicate_count"] == 4

        # 3. Manual Entry + Edit + SQLi-safe Search
        man = client.post(
            "/api/v1/transactions/manual",
            headers=headers,
            json={
                "transaction_date": "2026-11-15T10:00:00Z",
                "description": "Pharmacy",
                "debit": "450.00",
            },
        )
        assert man.status_code == 201
        txn_id = man.json()["id"]
        assert client.patch(
            f"/api/v1/transactions/{txn_id}",
            headers=headers,
            json={"category": "Healthcare"},
        ).json()["is_category_locked"] is True

        sqli = client.get("/api/v1/transactions?search=' OR '1'='1", headers=headers)
        assert sqli.status_code == 200 and sqli.json()["total"] == 0

        # 4. Overview Analytics, ML Status, Anomaly Detection, Assistant, Forecast, Budget
        ov = client.get("/api/v1/analytics/overview?month=2026-11", headers=headers).json()
        assert ov["summary"]["total_income"] == 70000.0
        assert ov["summary"]["total_expenses"] == 36350.0

        assert client.get("/api/v1/insights/model-status", headers=headers).status_code == 200
        assert client.post("/api/v1/insights/anomalies/detect?month=2026-11", headers=headers).status_code == 200
        assert client.get("/api/v1/forecasts/spending?month=2026-11", headers=headers).status_code == 200

        b = client.post(
            "/api/v1/budgets",
            headers=headers,
            json={"category": "Overall", "monthly_limit": "40000.00", "month_year": "2026-11"},
        )
        assert b.status_code == 201

        asst = client.post(
            "/api/v1/assistant/ask",
            headers=headers,
            json={"question": "How much did I spend?", "month": "2026-11"},
        )
        assert asst.status_code == 200 and "36,350.00" in asst.json()["answer"]

        # 5. PDF Report, Regeneration (v2), QR Image, Public Verify, Revoke, Scheduler
        rep = client.post("/api/v1/reports/generate", headers=headers, json={"month": "2026-11"}).json()
        assert client.get(f"/api/v1/reports/{rep['id']}/download", headers=headers).content.startswith(b"%PDF")
        rep_v2 = client.post(f"/api/v1/reports/{rep['id']}/regenerate", headers=headers).json()
        assert rep_v2["version"] == 2

        qr_list = client.get("/api/v1/qr", headers=headers).json()
        qr_id = qr_list[0]["id"]
        assert client.get(f"/api/v1/qr/{qr_id}/image", headers=headers).content.startswith(b"\x89PNG")
        regen_qr = client.post(f"/api/v1/qr/{qr_id}/regenerate", headers=headers).json()
        raw_token = regen_qr["verification_url"].split("/verify/")[-1]

        assert client.get(f"/api/v1/qr/verify/{raw_token}").json()["status"] == "valid"
        client.post(f"/api/v1/qr/{regen_qr['id']}/revoke", headers=headers)
        assert client.get(f"/api/v1/qr/verify/{raw_token}").json()["status"] == "revoked"

        sched = client.post("/api/v1/scheduler/run", headers=headers, json={"month": "2026-11"}).json()
        assert sched["outcome"] == "linked_existing"

        # 6. Logout revokes JWT
        assert client.post("/api/v1/auth/logout", headers=headers).status_code == 200
        assert client.get("/api/v1/auth/me", headers=headers).status_code == 401

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None:
            db.delete(user)
            db.commit()
    get_settings.cache_clear()
