"""Stage 3 tests: CSV, Excel, PDF, scanned PDF, duplicates, refunds, manual entry, isolation, and PostgreSQL persistence."""

import io
import uuid

import openpyxl
import pytest
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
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
    """TestClient backed by isolated in-memory SQLite and temp upload folder."""
    monkeypatch.setenv("SECRET_KEY", "stage3-test-ephemeral-signing-key-32b!")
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
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    get_settings.cache_clear()


def _auth_headers(client: TestClient, email: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Tester", "password": "Password123!"},
    )
    assert res.status_code == 201
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _build_pdf_with_text(lines: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    y = 750
    for line in lines:
        c.drawString(50, y, line)
        y -= 20
    c.save()
    return buf.getvalue()


def _build_scanned_pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.rect(50, 50, 200, 200)  # Graphics only, zero extractable text
    c.save()
    return buf.getvalue()


def test_csv_upload_missing_values_refunds_and_confirm(client: TestClient) -> None:
    """CSV with refunds, debit/credit, missing row values, and confirmation."""
    headers = _auth_headers(client, "csv@example.com")
    csv_data = (
        "Date,Description,Debit,Credit,Balance,Reference ID\n"
        "2026-12-01,UPI/ZOMATO/Lunch,450.00,,19550.00,UTR1001\n"
        "2026-12-02,Refund from Amazon,,1200.00,20750.00,UTR1002\n"
        "bad-date,Broken row,,,100.00,\n"
    ).encode("utf-8")

    up = client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": ("bank.csv", csv_data, "text/csv")},
    )
    assert up.status_code == 201
    body = up.json()
    assert body["row_count"] == 3
    assert body["valid_count"] == 2
    assert body["invalid_count"] == 1
    assert body["preview_rows"][1]["transaction_nature"] == "refund"
    assert body["preview_rows"][1]["transaction_type"] == "credit"

    confirm = client.post(
        f"/api/v1/statements/{body['statement_id']}/confirm",
        headers=headers,
        json={"rows": body["preview_rows"]},
    )
    assert confirm.status_code == 200
    assert confirm.json()["imported_count"] == 2

    txns = client.get("/api/v1/transactions", headers=headers).json()["items"]
    assert len(txns) == 2


def test_excel_xlsx_phonepe_strategy_and_duplicates(client: TestClient) -> None:
    """XLSX upload with PhonePe format, duplicate detection, and same-date non-duplicate."""
    headers = _auth_headers(client, "xlsx@example.com")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Date", "Transaction Details", "Type", "Amount", "Transaction ID"])
    ws.append(["2026-12-03", "Paid to Coffee Shop", "DEBIT", "250.00", "PP111"])
    ws.append(["2026-12-03", "Paid to Book Store", "DEBIT", "250.00", "PP222"])
    buf = io.BytesIO()
    wb.save(buf)

    up1 = client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={
            "file": (
                "phonepe.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={"parser_strategy": "auto"},
    )
    assert up1.status_code == 201
    b1 = up1.json()
    assert b1["duplicate_count"] == 0
    assert b1["valid_count"] == 2

    client.post(
        f"/api/v1/statements/{b1['statement_id']}/confirm",
        headers=headers,
        json={"rows": b1["preview_rows"]},
    )

    # Re-uploading same file should flag both by Transaction ID
    up2 = client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={
            "file": (
                "phonepe.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert up2.status_code == 201
    assert up2.json()["duplicate_count"] == 2


def test_pdf_text_and_scanned_pdf_detection(client: TestClient) -> None:
    """Text PDF extracts transactions; scanned PDF reports ocr_required=True."""
    headers = _auth_headers(client, "pdf@example.com")
    text_pdf = _build_pdf_with_text(
        [
            "2026-12-04 UPI/SWIGGY/Dinner 540.00 18000.00",
            "2026-12-05 NEFT Salary Credit 50000.00 68000.00",
        ]
    )
    up_text = client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": ("stmt.pdf", text_pdf, "application/pdf")},
    )
    assert up_text.status_code == 201
    assert up_text.json()["ocr_required"] is False
    assert up_text.json()["valid_count"] == 2

    scanned_pdf = _build_scanned_pdf()
    up_scan = client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": ("scan.pdf", scanned_pdf, "application/pdf")},
    )
    assert up_scan.status_code == 201
    assert up_scan.json()["ocr_required"] is True
    assert up_scan.json()["status"] == "ocr_required"


def test_invalid_and_empty_file_rejection(client: TestClient) -> None:
    """Reject unsupported extensions, empty files, and forged magic headers."""
    headers = _auth_headers(client, "invalid@example.com")

    bad_ext = client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": ("script.exe", b"hello", "application/octet-stream")},
    )
    assert bad_ext.status_code == 400

    empty_csv = client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": ("empty.csv", b"", "text/csv")},
    )
    assert empty_csv.status_code == 400

    forged_pdf = client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": ("fake.pdf", b"not-a-pdf", "application/pdf")},
    )
    assert forged_pdf.status_code == 400


def test_manual_transaction_entry_and_user_isolation(client: TestClient) -> None:
    """Manual entry validates debit/credit and enforces strict user isolation."""
    h_a = _auth_headers(client, "manual_a@example.com")
    h_b = _auth_headers(client, "manual_b@example.com")

    bad_manual = client.post(
        "/api/v1/transactions/manual",
        headers=h_a,
        json={
            "transaction_date": "2026-12-06T00:00:00Z",
            "description": "Both debit and credit",
            "debit": "100.00",
            "credit": "100.00",
            "category": "Shopping",
        },
    )
    assert bad_manual.status_code == 422

    ok_manual = client.post(
        "/api/v1/transactions/manual",
        headers=h_a,
        json={
            "transaction_date": "2026-12-06T00:00:00Z",
            "description": "Pharmacy purchase",
            "merchant_name": "Apollo",
            "debit": "350.00",
            "balance": "15000.00",
            "category": "Healthcare",
        },
    )
    assert ok_manual.status_code == 201

    assert len(client.get("/api/v1/transactions", headers=h_a).json()["items"]) == 1
    assert len(client.get("/api/v1/transactions", headers=h_b).json()["items"]) == 0


def test_postgresql_live_persistence_roundtrip() -> None:
    """Verify real PostgreSQL persistence and clean up the temporary test user."""
    if not check_database_connection():
        pytest.skip("PostgreSQL not reachable in this environment")

    app.dependency_overrides.clear()
    email = f"pg_stage3_{uuid.uuid4().hex[:8]}@example.com"
    with TestClient(app) as live_client:
        reg = live_client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "full_name": "PG Persist",
                "password": "Password123!",
            },
        )
        assert reg.status_code == 201
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        manual = live_client.post(
            "/api/v1/transactions/manual",
            headers=headers,
            json={
                "transaction_date": "2026-12-07T00:00:00Z",
                "description": "PG Persistence Check",
                "debit": "125.50",
                "category": "Bills & Utilities",
            },
        )
        assert manual.status_code == 201
        txns = live_client.get("/api/v1/transactions", headers=headers).json()["items"]
        assert len(txns) == 1
        assert txns[0]["description"] == "PG Persistence Check"

    # Clean up only the ephemeral test user (cascade deletes its test txn)
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None:
            db.delete(user)
            db.commit()
