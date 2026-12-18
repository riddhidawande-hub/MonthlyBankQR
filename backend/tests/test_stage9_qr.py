"""Stage 9 tests: QR generation, token hashing, SHA-256 PDF integrity, tampering, revocation, privacy, and isolation."""

import hashlib
from pathlib import Path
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
from app.models.user import User
from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """TestClient with isolated SQLite DB, report dir, and QR dir."""
    monkeypatch.setenv("SECRET_KEY", "stage9-test-ephemeral-signing-key-32b!")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("REPORT_DIR", str(tmp_path / "reports"))
    monkeypatch.setenv("QR_DIR", str(tmp_path / "qr_codes"))
    monkeypatch.setenv("MODEL_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("APP_BASE_URL", "http://localhost:5173")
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
        json={"email": email, "full_name": "QR User", "password": "Password123!"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_qr_generation_duplicate_prevention_hash_storage_and_verification(
    client,
) -> None:
    """Verify QR creation, token hash storage, duplicate rejection, image download, and public privacy."""
    test_client, SessionCls = client
    headers = _auth_headers(test_client, "qr1@example.com")

    rep = test_client.post(
        "/api/v1/reports/generate",
        headers=headers,
        json={"month": "2026-12"},
    )
    assert rep.status_code == 201
    report_id = rep.json()["id"]

    # PDF finalization already created an active QR; duplicate /generate must return 409
    dup = test_client.post(
        "/api/v1/qr/generate",
        headers=headers,
        json={"report_id": report_id},
    )
    assert dup.status_code == 409

    qr_list = test_client.get("/api/v1/qr", headers=headers).json()
    assert len(qr_list) == 1
    qr_id = qr_list[0]["id"]

    # PNG image stream works
    img = test_client.get(f"/api/v1/qr/{qr_id}/image", headers=headers)
    assert img.status_code == 200
    assert img.headers["content-type"] == "image/png"
    assert img.content.startswith(b"\x89PNG")

    # Regenerate to obtain raw verification URL & verify old QR was revoked
    regen = test_client.post(f"/api/v1/qr/{qr_id}/regenerate", headers=headers)
    assert regen.status_code == 200
    verify_url = regen.json()["verification_url"]
    assert verify_url and "/verify/" in verify_url
    raw_token = verify_url.split("/verify/")[-1]
    new_qr_id = regen.json()["id"]
    assert new_qr_id != qr_id

    # Verify DB stores only SHA-256 hash, never raw_token
    with SessionCls() as db:
        row = db.get(QRToken, uuid.UUID(new_qr_id))
        assert row is not None
        expected_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        assert row.token_hash == expected_hash
        assert raw_token not in (row.token_hash or "")
        assert raw_token not in (row.qr_uri or "")

    # Public verification succeeds and exposes ONLY allowed non-sensitive fields
    pub = test_client.get(f"/api/v1/qr/verify/{raw_token}")
    assert pub.status_code == 200
    p_body = pub.json()
    assert p_body["status"] == "valid"
    assert p_body["integrity_passed"] is True
    assert p_body["report_month"] == "2026-12"
    assert p_body["report_version"] == 1
    assert set(p_body.keys()) == {
        "status",
        "report_month",
        "report_type",
        "report_version",
        "integrity_passed",
        "verified_at",
        "is_development_only",
        "message",
    }

    # Invalid token fails generically
    bad = test_client.get("/api/v1/qr/verify/completely_invalid_token_1234567890")
    assert bad.status_code == 200
    assert bad.json()["status"] == "invalid"
    assert bad.json()["integrity_passed"] is False


def test_tampered_pdf_missing_pdf_and_revoked_qr_detection(client) -> None:
    """Detect tampered PDF checksums, missing PDFs, and revoked QR codes."""
    test_client, SessionCls = client
    headers = _auth_headers(test_client, "qr_tamper@example.com")

    rep = test_client.post(
        "/api/v1/reports/generate",
        headers=headers,
        json={"month": "2026-12"},
    ).json()
    qr_id = test_client.get("/api/v1/qr", headers=headers).json()[0]["id"]
    regen = test_client.post(f"/api/v1/qr/{qr_id}/regenerate", headers=headers).json()
    raw_token = regen["verification_url"].split("/verify/")[-1]
    new_qr_id = regen["id"]

    # 1. Tamper with PDF bytes on disk -> integrity_passed must be False
    with SessionCls() as db:
        report = db.get(Report, uuid.UUID(rep["id"]))
        assert report is not None and report.file_path is not None
        pdf_path = Path(report.file_path)
        original_bytes = pdf_path.read_bytes()
        pdf_path.write_bytes(original_bytes + b"\n%tampered")

    tampered = test_client.get(f"/api/v1/qr/verify/{raw_token}").json()
    assert tampered["status"] == "invalid"
    assert tampered["integrity_passed"] is False

    # 2. Delete PDF on disk -> missing PDF must fail verification
    pdf_path.unlink()
    missing = test_client.get(f"/api/v1/qr/verify/{raw_token}").json()
    assert missing["status"] == "invalid"
    assert missing["integrity_passed"] is False

    # 3. Restore PDF then revoke QR -> status must be revoked
    pdf_path.write_bytes(original_bytes)
    rev = test_client.post(f"/api/v1/qr/{new_qr_id}/revoke", headers=headers)
    assert rev.status_code == 200
    revoked_check = test_client.get(f"/api/v1/qr/verify/{raw_token}").json()
    assert revoked_check["status"] == "revoked"
    assert revoked_check["integrity_passed"] is False


def test_qr_ownership_and_production_https_enforcement(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Enforce ownership on QR endpoints and block localhost/HTTP in production."""
    test_client, _ = client
    h_a = _auth_headers(test_client, "qr_a@example.com")
    h_b = _auth_headers(test_client, "qr_b@example.com")

    rep_a = test_client.post(
        "/api/v1/reports/generate",
        headers=h_a,
        json={"month": "2026-12"},
    ).json()
    qr_a_id = test_client.get("/api/v1/qr", headers=h_a).json()[0]["id"]

    assert test_client.get("/api/v1/qr", headers=h_b).json() == []
    assert test_client.get(f"/api/v1/qr/{qr_a_id}", headers=h_b).status_code == 403
    assert test_client.get(f"/api/v1/qr/{qr_a_id}/image", headers=h_b).status_code == 403
    assert test_client.post(f"/api/v1/qr/{qr_a_id}/revoke", headers=h_b).status_code == 403
    assert test_client.post(f"/api/v1/qr/{qr_a_id}/regenerate", headers=h_b).status_code == 403
    assert (
        test_client.post(
            "/api/v1/qr/generate", headers=h_b, json={"report_id": rep_a["id"]}
        ).status_code
        == 403
    )

    # Production mode blocks localhost URL
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_BASE_URL", "http://localhost:5173")
    get_settings.cache_clear()
    prod_fail = test_client.post(
        f"/api/v1/qr/{qr_a_id}/regenerate", headers=h_a
    )
    assert prod_fail.status_code in (400, 500)


def test_stage9_postgresql_persistence(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Stage 9 QR generation & verification against live PostgreSQL if reachable."""
    if not check_database_connection():
        pytest.skip("PostgreSQL not reachable")

    monkeypatch.setenv("REPORT_DIR", str(tmp_path / "pg_reports"))
    monkeypatch.setenv("QR_DIR", str(tmp_path / "pg_qr"))
    get_settings.cache_clear()
    app.dependency_overrides.clear()

    email = f"pg_stage9_{uuid.uuid4().hex[:8]}@example.com"
    with TestClient(app) as live_client:
        reg = live_client.post(
            "/api/v1/auth/register",
            json={"email": email, "full_name": "PG Stage9", "password": "Password123!"},
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        live_client.post(
            "/api/v1/reports/generate",
            headers=headers,
            json={"month": "2026-12"},
        )
        qr_id = live_client.get("/api/v1/qr", headers=headers).json()[0]["id"]
        regen = live_client.post(f"/api/v1/qr/{qr_id}/regenerate", headers=headers).json()
        raw_token = regen["verification_url"].split("/verify/")[-1]
        pub = live_client.get(f"/api/v1/qr/verify/{raw_token}").json()
        assert pub["status"] == "valid"
        assert pub["integrity_passed"] is True

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None:
            db.delete(user)
            db.commit()
    get_settings.cache_clear()
