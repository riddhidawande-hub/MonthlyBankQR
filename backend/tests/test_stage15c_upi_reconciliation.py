"""Stage 15C tests: PhonePe/GPay parsers, source tracking, bank-to-UPI reconciliation, analytics non-double-counting, and IDOR."""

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
from app.services.gpay_parser import parse_gpay_export
from app.services.phonepe_parser import parse_phonepe_export
from app.services.statement_parser import StatementUploadError
from app.main import app


@pytest.fixture()
def s15c_client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SECRET_KEY", "stage15c-test-ephemeral-signing-key-32b!")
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
        yield client, TestingSession
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    get_settings.cache_clear()


def _auth(client: TestClient, email: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "UPI User", "password": "StrongPassword123!"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_phonepe_and_gpay_parsers_synthetic_fixtures() -> None:
    phonepe_csv = (
        "Date,Transaction Details,Type,Amount,Status,UTR No.\n"
        "2026-03-05,Paid to Swiggy,DEBIT,450.00,SUCCESS,406512345678\n"
        "2026-03-06,Failed Zomato Attempt,DEBIT,300.00,FAILED,406600000001\n"
        "2026-03-07,Refund from Amazon,CREDIT,200.00,SUCCESS,406712345679\n"
        "bad-date,Broken Row,DEBIT,not-a-number,SUCCESS,406800000002\n"
    ).encode("utf-8")
    pp = parse_phonepe_export("phonepe_synthetic.csv", phonepe_csv)
    assert pp.real_format_verified is False
    assert pp.skipped_failed_count == 1
    assert pp.invalid_count == 1
    assert len(pp.valid_rows) == 2
    assert pp.valid_rows[0].reference_id == "406512345678"
    assert pp.valid_rows[1].transaction_nature == "refund"

    # Google Pay synthetic export with optional columns omitted
    gpay_csv = (
        "Time,Description,Type,Amount,Transaction ID\n"
        "2026-03-08,Uber India,DEBIT,280.00,GPY9988776655\n"
    ).encode("utf-8")
    gp = parse_gpay_export("gpay_synthetic.csv", gpay_csv)
    assert gp.real_format_verified is False
    assert len(gp.valid_rows) == 1
    assert gp.valid_rows[0].reference_id == "GPY9988776655"

    with pytest.raises(StatementUploadError):
        parse_phonepe_export("bad.exe", b"MZ")
    with pytest.raises(StatementUploadError):
        parse_gpay_export("empty.csv", b"")


def _upload_and_confirm(
    client: TestClient,
    headers: dict[str, str],
    filename: str,
    csv_bytes: bytes,
    strategy: str,
    include_duplicates: bool = False,
) -> dict:
    up = client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": (filename, csv_bytes, "text/csv")},
        data={"parser_strategy": strategy},
    )
    assert up.status_code == 201, up.text
    stmt_id = up.json()["statement_id"]
    rows = up.json()["preview_rows"]
    conf_rows = [
        {
            "row_index": r["row_index"],
            "transaction_date": r["transaction_date"],
            "description": r["description"],
            "merchant_name": r["merchant_name"],
            "debit": r["debit"],
            "credit": r["credit"],
            "amount": r["amount"],
            "transaction_type": r["transaction_type"],
            "transaction_nature": r["transaction_nature"],
            "balance": r["balance"],
            "reference_id": r["reference_id"],
            "category": r["category"],
            "is_duplicate": r["is_duplicate"],
            "include": True if include_duplicates else (not r["is_duplicate"]),
        }
        for r in rows
    ]
    conf = client.post(
        f"/api/v1/statements/{stmt_id}/confirm",
        headers=headers,
        json={"rows": conf_rows},
    )
    assert conf.status_code == 200, conf.text
    return conf.json()


def test_reconciliation_tiers_analytics_no_double_counting_and_idor(s15c_client) -> None:
    client, TestingSession = s15c_client
    headers_a = _auth(client, "recon_a@example.com")
    headers_b = _auth(client, "recon_b@example.com")

    bank_csv = (
        "Date,Description,Debit,Credit,Reference ID\n"
        "2026-03-10,UPI/SWIGGY/411122223333,500.00,,411122223333\n"
        "2026-03-11,POS ZOMATO DINING,350.00,,\n"
        "2026-03-12,NEFT SALARY CREDIT,,10000.00,SAL202603\n"
    ).encode("utf-8")
    _upload_and_confirm(client, headers_a, "bank_mar.csv", bank_csv, "generic_bank")

    # PhonePe export: 1 exact UTR match (Swiggy 500), 1 uncertain near-match (Zomato 350, +1 day, no UTR), 1 distinct (Metro 120)
    phonepe_csv = (
        "Date,Transaction Details,Type,Amount,UTR No.\n"
        "2026-03-10,Paid to Swiggy,DEBIT,500.00,411122223333\n"
        "2026-03-12,Paid to Zomato Dining,DEBIT,350.00,\n"
        "2026-03-14,Metro Rail Recharge,DEBIT,120.00,998877665544\n"
    ).encode("utf-8")
    _upload_and_confirm(
        client, headers_a, "phonepe_mar.csv", phonepe_csv, "phonepe_export", include_duplicates=True
    )

    # Duplicate re-upload of PhonePe row should flag duplicate
    dup_up = client.post(
        "/api/v1/statements/upload",
        headers=headers_a,
        files={"file": ("phonepe_dup.csv", phonepe_csv, "text/csv")},
        data={"parser_strategy": "phonepe_export"},
    )
    assert dup_up.status_code == 201
    assert dup_up.json()["duplicate_count"] >= 2

    # Run reconciliation
    recon = client.post("/api/v1/reconciliation/run", headers=headers_a)
    assert recon.status_code == 200
    assert recon.json()["auto_linked_count"] == 1
    assert recon.json()["pending_review_count"] == 1

    # Before resolving uncertain Zomato match: Swiggy 500 is deduplicated, Zomato 350*2 + Metro 120 = 1320
    ov1 = client.get("/api/v1/analytics/overview?month=2026-03", headers=headers_a).json()
    assert ov1["summary"]["total_expenses"] == 1320.0

    # Pending review list contains Zomato uncertain pair
    pending = client.get("/api/v1/reconciliation/pending", headers=headers_a).json()
    assert len(pending) == 1
    match_id = pending[0]["id"]

    # User B cannot resolve User A's match (IDOR -> 403)
    assert (
        client.post(
            f"/api/v1/reconciliation/{match_id}/resolve",
            headers=headers_b,
            json={"action": "confirm_duplicate"},
        ).status_code
        == 403
    )

    # User A confirms Zomato is the same transaction -> expenses drop to 500 + 350 + 120 = 970.0
    res = client.post(
        f"/api/v1/reconciliation/{match_id}/resolve",
        headers=headers_a,
        json={"action": "confirm_duplicate"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "confirmed_duplicate"

    ov2 = client.get("/api/v1/analytics/overview?month=2026-03", headers=headers_a).json()
    assert ov2["summary"]["total_expenses"] == 970.0

    # All 6 original transactions remain preserved in DB
    with TestingSession() as db:
        all_txns = db.scalars(select(Transaction)).all()
        assert len(all_txns) == 6
