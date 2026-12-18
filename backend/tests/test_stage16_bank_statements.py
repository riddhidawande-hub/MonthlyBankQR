"""Stage 16 tests: Universal Indian bank format detection, date/number formats, balance validation, and XLSX/PDF support."""

import io

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_db
import app.models  # noqa: F401
from app.main import app


@pytest.fixture()
def s16_client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SECRET_KEY", "stage16-test-ephemeral-signing-key-32b!")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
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
        yield client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    get_settings.cache_clear()


def _auth(client: TestClient, email: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Bank Format User", "password": "StrongPassword123!"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_indian_bank_auto_detection_and_balance_validation(s16_client) -> None:
    headers = _auth(s16_client, "banks16@example.com")

    # 1. HDFC synthetic layout (with Indian comma formatting and continuous balances)
    hdfc_csv = (
        "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
        "01/06/2026,NEFT SALARY CREDIT,REFHDFC01,01/06/2026,,1,00,000.00,1,20,000.00\n"
        "02/06/2026,UPI/SWIGGY/FOOD,REFHDFC02,02/06/2026,500.00,,1,19,500.00\n"
    ).encode("utf-8")
    # Note: quoted Indian commas in CSV
    hdfc_csv = (
        'Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance\n'
        '01/06/2026,NEFT SALARY CREDIT,REFHDFC01,01/06/2026,,"1,00,000.00","1,20,000.00"\n'
        '02/06/2026,UPI/SWIGGY/FOOD,REFHDFC02,02/06/2026,500.00,,"1,19,500.00"\n'
    ).encode("utf-8")
    r_hdfc = s16_client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": ("hdfc.csv", hdfc_csv, "text/csv")},
        data={"parser_strategy": "auto"},
    )
    assert r_hdfc.status_code == 201
    b_hdfc = r_hdfc.json()
    assert b_hdfc["parser_strategy"] == "hdfc_bank"
    vr = b_hdfc["validation_report"]
    assert vr["real_format_verified"] is False
    assert vr["balance_available"] is True
    assert vr["balance_checks_passed"] is True
    assert vr["opening_balance"] == "20000.00"
    assert vr["closing_balance"] == "119500.00"

    # 2. SBI synthetic layout (DD-MMM-YYYY)
    sbi_csv = (
        "Txn Date,Value Date,Description,Ref No./Cheque No.,Debit,Credit,Balance\n"
        "05-Jun-2026,05-Jun-2026,UPI/UBER/RIDE,SBIRef01,250.00,,9750.00\n"
        "06-Jun-2026,06-Jun-2026,CASHBACK CREDIT,SBIRef02,,50.00,9800.00\n"
    ).encode("utf-8")
    r_sbi = s16_client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": ("sbi.csv", sbi_csv, "text/csv")},
        data={"parser_strategy": "auto"},
    )
    assert r_sbi.status_code == 201
    assert r_sbi.json()["parser_strategy"] == "sbi_bank"
    assert r_sbi.json()["validation_report"]["balance_checks_passed"] is True

    # 3. ICICI synthetic layout
    icici_csv = (
        "Transaction Date,Transaction Remarks,Cheque Number,Withdrawal Amount (INR ),Deposit Amount (INR ),Balance (INR )\n"
        "07/06/2026,POS/AMAZON/PURCHASE,ICICI01,1500.00,,18500.00\n"
    ).encode("utf-8")
    r_icici = s16_client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": ("icici.csv", icici_csv, "text/csv")},
        data={"parser_strategy": "auto"},
    )
    assert r_icici.status_code == 201
    assert r_icici.json()["parser_strategy"] == "icici_bank"

    # 4. Axis synthetic layout (DD.MM.YYYY)
    axis_csv = (
        "Tran Date,CHQNO,PARTICULARS,DR,CR,BAL\n"
        "08.06.2026,AX01,UPI/ZOMATO,400.00,,9600.00\n"
    ).encode("utf-8")
    r_axis = s16_client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": ("axis.csv", axis_csv, "text/csv")},
        data={"parser_strategy": "auto"},
    )
    assert r_axis.status_code == 201
    assert r_axis.json()["parser_strategy"] == "axis_bank"

    # 5. Kotak synthetic XLSX layout
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Transaction Date", "Description", "Chq / Ref No.", "Amount", "Dr / Cr", "Balance"])
    ws.append(["09-06-2026", "NETFLIX PLAN", "KTK01", "649.00", "DR", "14351.00"])
    buf = io.BytesIO()
    wb.save(buf)
    r_kotak = s16_client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={
            "file": (
                "kotak.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={"parser_strategy": "auto"},
    )
    assert r_kotak.status_code == 201
    assert r_kotak.json()["parser_strategy"] == "kotak_bank"
    assert r_kotak.json()["file_type"] == "xlsx"


def test_balance_mismatch_missing_balance_and_unsupported_rejection(s16_client) -> None:
    headers = _auth(s16_client, "val16@example.com")

    # Balance mismatch detected cleanly
    mismatch_csv = (
        "Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
        "01/06/2026,POS/STORE A,100.00,,900.00\n"
        "02/06/2026,POS/STORE B,200.00,,500.00\n"
    ).encode("utf-8")
    r_mm = s16_client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": ("mismatch.csv", mismatch_csv, "text/csv")},
    )
    assert r_mm.status_code == 201
    vr_mm = r_mm.json()["validation_report"]
    assert vr_mm["balance_checks_passed"] is False
    assert vr_mm["balance_mismatches_count"] == 1

    # Missing balance never fabricated
    no_bal_csv = (
        "Date,Description,Debit,Credit\n"
        "2026-06-03,UPI/COFFEE,150.00,\n"
    ).encode("utf-8")
    r_nb = s16_client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": ("nobal.csv", no_bal_csv, "text/csv")},
    )
    assert r_nb.status_code == 201
    vr_nb = r_nb.json()["validation_report"]
    assert vr_nb["balance_available"] is False
    assert vr_nb["opening_balance"] is None
    assert vr_nb["closing_balance"] is None

    # Unsupported file rejected with 400
    r_bad = s16_client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": ("statement.txt", b"hello", "text/plain")},
    )
    assert r_bad.status_code == 400
