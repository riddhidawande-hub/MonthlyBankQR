"""Stage 8 tests: ReportLab PDF generation, totals, refunds/transfers, empty/incomplete months, versioning, isolation, and PostgreSQL."""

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
    """TestClient with isolated SQLite DB and temp report directory."""
    monkeypatch.setenv("SECRET_KEY", "stage8-test-ephemeral-signing-key-32b!")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("REPORT_DIR", str(tmp_path / "reports"))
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
        json={"email": email, "full_name": "Report User", "password": "Password123!"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_pdf_generation_totals_refunds_transfers_special_chars_and_download(
    client: TestClient,
) -> None:
    """Generate PDF with special chars, long merchant, refunds, transfers, and verify download & no path leak."""
    headers = _auth_headers(client, "rep1@example.com")

    csv_data = (
        "Date,Description,Merchant,Debit,Credit,Reference ID\n"
        "2026-12-01,Salary Credit,, ,75000.00,R1\n"
        "2026-12-02,Order at A&B <Store> \"Special\",Very Long Merchant Name Corporation Private Limited International Branch 2026,2500.00,,R2\n"
        "2026-12-03,Refund A&B,A&B Store,,500.00,R3\n"
        "2026-12-04,Self Transfer,Own Bank,10000.00,,R4\n"
    ).encode("utf-8")

    up = client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": ("dec.csv", csv_data, "text/csv")},
    )
    assert up.status_code == 201
    client.post(
        f"/api/v1/statements/{up.json()['statement_id']}/confirm",
        headers=headers,
        json={"rows": up.json()["preview_rows"]},
    )

    gen = client.post(
        "/api/v1/reports/generate",
        headers=headers,
        json={"month": "2026-12"},
    )
    assert gen.status_code == 201
    body = gen.json()
    assert body["status"] == "generated"
    assert body["version"] == 1
    assert "file_path" not in body  # Never expose internal paths
    assert float(body["total_income"]) == 75000.00
    assert float(body["total_expense"]) == 2000.00  # 2500 - 500 refund, excludes 10000 transfer
    assert float(body["net_savings"]) == 73000.00
    assert body["is_incomplete_month"] is True

    # Download PDF
    dl = client.get(f"/api/v1/reports/{body['id']}/download", headers=headers)
    assert dl.status_code == 200
    assert dl.headers["content-type"] == "application/pdf"
    assert dl.content.startswith(b"%PDF")
    assert len(dl.content) > 1000


def test_empty_month_and_regeneration_versioning(client: TestClient) -> None:
    """Empty month generates valid PDF; regeneration creates v2 while preserving v1."""
    headers = _auth_headers(client, "rep_ver@example.com")

    r1 = client.post(
        "/api/v1/reports/generate",
        headers=headers,
        json={"month": "2025-02"},
    )
    assert r1.status_code == 201
    assert r1.json()["version"] == 1
    assert r1.json()["transaction_count"] == 0

    r2 = client.post(
        f"/api/v1/reports/{r1.json()['id']}/regenerate",
        headers=headers,
    )
    assert r2.status_code == 201
    assert r2.json()["version"] == 2
    assert r2.json()["id"] != r1.json()["id"]

    history = client.get("/api/v1/reports", headers=headers).json()
    assert len(history) == 2
    assert {h["version"] for h in history} == {1, 2}


def test_report_ownership_and_authorization(client: TestClient) -> None:
    """User B cannot view, check status, regenerate, or download User A's report."""
    h_a = _auth_headers(client, "rep_a@example.com")
    h_b = _auth_headers(client, "rep_b@example.com")

    rep_a = client.post(
        "/api/v1/reports/generate",
        headers=h_a,
        json={"month": "2026-12"},
    ).json()
    rid = rep_a["id"]

    assert client.get("/api/v1/reports", headers=h_b).json() == []
    assert client.get(f"/api/v1/reports/{rid}", headers=h_b).status_code == 403
    assert client.get(f"/api/v1/reports/{rid}/status", headers=h_b).status_code == 403
    assert client.post(f"/api/v1/reports/{rid}/regenerate", headers=h_b).status_code == 403
    assert client.get(f"/api/v1/reports/{rid}/download", headers=h_b).status_code == 403


def test_stage8_postgresql_persistence(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Stage 8 report generation, versioning, and download against live PostgreSQL."""
    if not check_database_connection():
        pytest.skip("PostgreSQL not reachable")

    monkeypatch.setenv("REPORT_DIR", str(tmp_path / "pg_reports"))
    get_settings.cache_clear()
    app.dependency_overrides.clear()

    email = f"pg_stage8_{uuid.uuid4().hex[:8]}@example.com"
    with TestClient(app) as live_client:
        reg = live_client.post(
            "/api/v1/auth/register",
            json={"email": email, "full_name": "PG Stage8", "password": "Password123!"},
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        live_client.post(
            "/api/v1/transactions/manual",
            headers=headers,
            json={
                "transaction_date": "2026-12-05T10:00:00Z",
                "description": "PG Report Txn",
                "debit": "950.00",
                "category": "Shopping",
            },
        )

        gen = live_client.post(
            "/api/v1/reports/generate",
            headers=headers,
            json={"month": "2026-12"},
        )
        assert gen.status_code == 201
        rid = gen.json()["id"]
        assert float(gen.json()["total_expense"]) == 950.00

        dl = live_client.get(f"/api/v1/reports/{rid}/download", headers=headers)
        assert dl.status_code == 200
        assert dl.content.startswith(b"%PDF")

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None:
            db.delete(user)
            db.commit()
    get_settings.cache_clear()
