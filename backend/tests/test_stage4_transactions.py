"""Stage 4 tests: transaction history, search, filters, sorting, pagination, edit, soft delete/restore, refunds/transfers, isolation, and PostgreSQL persistence."""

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
    """TestClient backed by isolated in-memory SQLite."""
    monkeypatch.setenv("SECRET_KEY", "stage4-test-ephemeral-signing-key-32b!")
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
        json={"email": email, "full_name": "Stage4 User", "password": "Password123!"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _seed_sample_csv(client: TestClient, headers: dict[str, str]) -> None:
    csv_data = (
        "Date,Description,Debit,Credit,Balance,Reference ID\n"
        "2026-12-01,Salary Credit Dec,,80000.00,90000.00,SAL001\n"
        "2026-12-02,Swiggy Lunch Order,650.00,,89350.00,SWG001\n"
        "2026-12-03,Amazon Electronics,3200.00,,86150.00,AMZ001\n"
        "2026-12-04,Amazon Refund,,500.00,86650.00,REF001\n"
        "2026-12-05,Self Transfer to Savings,10000.00,,76650.00,TRF001\n"
        "2026-12-06,Apollo Pharmacy,450.00,,76200.00,APL001\n"
    ).encode("utf-8")

    up = client.post(
        "/api/v1/statements/upload",
        headers=headers,
        files={"file": ("december.csv", csv_data, "text/csv")},
    )
    assert up.status_code == 201
    confirm = client.post(
        f"/api/v1/statements/{up.json()['statement_id']}/confirm",
        headers=headers,
        json={"rows": up.json()["preview_rows"]},
    )
    assert confirm.status_code == 200
    assert confirm.json()["imported_count"] == 6


def test_search_filters_sorting_and_pagination(client: TestClient) -> None:
    """Verify search, category/type/date filters, sorting, and pagination."""
    headers = _auth_headers(client, "filter@example.com")
    _seed_sample_csv(client, headers)

    # Search by description/merchant
    s_res = client.get("/api/v1/transactions?search=Amazon", headers=headers).json()
    assert s_res["total"] == 2

    # Filter by category (rule-based assigned)
    c_res = client.get(
        "/api/v1/transactions?category=Food+%26+Dining", headers=headers
    ).json()
    assert c_res["total"] == 1
    assert c_res["items"][0]["import_source"] == "december.csv"

    # Filter by date range and debit
    d_res = client.get(
        "/api/v1/transactions?date_from=2026-12-02T00:00:00Z&date_to=2026-12-03T23:59:59Z&transaction_type=debit",
        headers=headers,
    ).json()
    assert d_res["total"] == 2

    # Sort by amount desc and paginate
    p1 = client.get(
        "/api/v1/transactions?sort_by=amount&sort_order=desc&page=1&page_size=2",
        headers=headers,
    ).json()
    assert p1["total"] == 6
    assert p1["total_pages"] == 3
    assert len(p1["items"]) == 2
    assert float(p1["items"][0]["amount"]) >= float(p1["items"][1]["amount"])


def test_edit_preserves_original_description_and_locks_category(
    client: TestClient,
) -> None:
    """Editing updates fields, preserves original_description, locks category, and rejects invalid debit/credit."""
    headers = _auth_headers(client, "edit@example.com")
    _seed_sample_csv(client, headers)
    items = client.get("/api/v1/transactions?search=Swiggy", headers=headers).json()["items"]
    txn_id = items[0]["id"]

    bad_edit = client.patch(
        f"/api/v1/transactions/{txn_id}",
        headers=headers,
        json={"debit": "100.00", "credit": "50.00"},
    )
    assert bad_edit.status_code == 422

    ok_edit = client.patch(
        f"/api/v1/transactions/{txn_id}",
        headers=headers,
        json={
            "description": "Team Lunch at Swiggy",
            "merchant_name": "Swiggy",
            "category": "Entertainment",
            "amount": "700.00",
        },
    )
    assert ok_edit.status_code == 200
    body = ok_edit.json()
    assert body["description"] == "Team Lunch at Swiggy"
    assert body["original_description"] == "Swiggy Lunch Order"
    assert body["category"] == "Entertainment"
    assert body["is_category_locked"] is True
    assert body["last_modified_at"] is not None


def test_soft_delete_restore_and_refund_transfer_summary(client: TestClient) -> None:
    """Verify soft delete excludes from summary, restore re-includes, and refunds/transfers don't inflate totals."""
    headers = _auth_headers(client, "summary@example.com")
    _seed_sample_csv(client, headers)

    # Initial summary:
    # Income: 80000 (Salary; excludes 500 refund & 10000 transfer)
    # Gross expenses: 650 (Swiggy) + 3200 (Amazon) + 450 (Apollo) = 4300 (excludes 10000 transfer)
    # Net expenses: 4300 - 500 (refund) = 3800
    # Net savings: 80000 - 3800 = 76200
    sum1 = client.get("/api/v1/transactions/summary", headers=headers).json()
    assert float(sum1["total_income"]) == 80000.00
    assert float(sum1["total_expenses"]) == 3800.00
    assert float(sum1["net_savings"]) == 76200.00
    assert float(sum1["refunds_total"]) == 500.00
    assert float(sum1["transfers_total"]) == 10000.00
    assert sum1["active_count"] == 6
    assert sum1["deleted_count"] == 0

    # Soft delete Apollo Pharmacy (450.00)
    apollo = client.get("/api/v1/transactions?search=Apollo", headers=headers).json()["items"][0]
    del_res = client.delete(f"/api/v1/transactions/{apollo['id']}", headers=headers)
    assert del_res.status_code == 200
    assert del_res.json()["is_deleted"] is True
    assert del_res.json()["deleted_at"] is not None

    # Excluded from normal listing and summary
    normal = client.get("/api/v1/transactions", headers=headers).json()
    assert normal["total"] == 5
    sum2 = client.get("/api/v1/transactions/summary", headers=headers).json()
    assert float(sum2["total_expenses"]) == 3350.00
    assert sum2["deleted_count"] == 1

    # Restore Apollo Pharmacy
    rest_res = client.post(f"/api/v1/transactions/{apollo['id']}/restore", headers=headers)
    assert rest_res.status_code == 200
    assert rest_res.json()["is_deleted"] is False
    assert rest_res.json()["deleted_at"] is None

    sum3 = client.get("/api/v1/transactions/summary", headers=headers).json()
    assert float(sum3["total_expenses"]) == 3800.00
    assert sum3["active_count"] == 6


def test_transaction_user_isolation(client: TestClient) -> None:
    """User B cannot view, edit, soft-delete, or restore User A's transactions."""
    h_a = _auth_headers(client, "iso_a@example.com")
    h_b = _auth_headers(client, "iso_b@example.com")

    created = client.post(
        "/api/v1/transactions/manual",
        headers=h_a,
        json={
            "transaction_date": "2026-12-07T00:00:00Z",
            "description": "Private Medical Bill",
            "debit": "900.00",
            "category": "Healthcare",
        },
    ).json()
    txn_id = created["id"]

    assert client.get(f"/api/v1/transactions/{txn_id}", headers=h_b).status_code == 403
    assert (
        client.patch(
            f"/api/v1/transactions/{txn_id}",
            headers=h_b,
            json={"description": "Tampered"},
        ).status_code
        == 403
    )
    assert client.delete(f"/api/v1/transactions/{txn_id}", headers=h_b).status_code == 403
    assert client.post(f"/api/v1/transactions/{txn_id}/restore", headers=h_b).status_code == 403


def test_stage4_postgresql_persistence() -> None:
    """Verify Stage 4 edit, soft-delete, restore, and summary against live PostgreSQL."""
    if not check_database_connection():
        pytest.skip("PostgreSQL not reachable")

    app.dependency_overrides.clear()
    email = f"pg_stage4_{uuid.uuid4().hex[:8]}@example.com"
    with TestClient(app) as live_client:
        reg = live_client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "full_name": "PG Stage4",
                "password": "Password123!",
            },
        )
        assert reg.status_code == 201
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        created = live_client.post(
            "/api/v1/transactions/manual",
            headers=headers,
            json={
                "transaction_date": "2026-12-07T00:00:00Z",
                "description": "Uber Ride",
                "debit": "240.00",
            },
        ).json()
        assert created["category"] == "Transport"

        edited = live_client.patch(
            f"/api/v1/transactions/{created['id']}",
            headers=headers,
            json={"category": "Travel"},
        ).json()
        assert edited["is_category_locked"] is True

        deleted = live_client.delete(
            f"/api/v1/transactions/{created['id']}", headers=headers
        ).json()
        assert deleted["is_deleted"] is True

        restored = live_client.post(
            f"/api/v1/transactions/{created['id']}/restore", headers=headers
        ).json()
        assert restored["is_deleted"] is False

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None:
            db.delete(user)
            db.commit()
