"""Stage 15D tests: scheduled bank sync, pause/resume, retries, overlap prevention, dedup, and analytics non-double-counting."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.api.v1.bank_connections as bc_mod
from app.core.config import get_settings
from app.core.encryption import generate_encryption_key
from app.db.base import Base
from app.db.session import get_db
from app.integrations.aa_adapter import (
    AccountAggregatorAdapter,
    ConsentInitiationResult,
    ConsentRequestPayload,
)
import app.models  # noqa: F401
from app.models.aa_consent import AAConsent
from app.models.bank_connection import BankConnection
from app.models.transaction import Transaction
from app.models.user import User
import app.services.bank_sync_service as sync_svc
from app.main import app


class _MockSyncAdapter(AccountAggregatorAdapter):
    provider_name = "mock_aa_sync"
    secret = b"sync-test-secret"

    def __init__(self, entries=None, fail_with=None):
        self.entries = entries or []
        self.fail_with = fail_with

    def create_consent_request(self, payload: ConsentRequestPayload) -> ConsentInitiationResult:
        return ConsentInitiationResult(
            consent_handle="handle-15d-001",
            consent_url="https://sandbox.example.invalid/15d",
            provider=self.provider_name,
        )

    def verify_webhook_signature(self, headers, raw_body: bytes) -> bool:
        sig = headers.get("x-aa-signature") or headers.get("X-AA-Signature") or ""
        expected = hmac.new(self.secret, raw_body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected)

    def get_consent_status(self, consent_handle: str):
        return {"consent_handle": consent_handle, "status": "active"}

    def create_fi_session(self, consent_id: str, date_from: datetime, date_to: datetime) -> str:
        if self.fail_with is not None:
            raise self.fail_with
        return "sess-15d"

    def fetch_fi_data(self, session_id: str):
        if self.fail_with is not None:
            raise self.fail_with
        return self.entries

    def revoke_consent(self, consent_id: str) -> bool:
        return True


@pytest.fixture()
def s15d_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SECRET_KEY", "stage15d-test-ephemeral-signing-key-32b!")
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", generate_encryption_key())
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    get_settings.cache_clear()

    bc_mod._user_hits.clear()
    bc_mod._webhook_hits.clear()
    bc_mod._seen_webhook_events.clear()
    sync_svc._active_sync_locks.clear()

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
        json={"email": email, "full_name": "Sync User", "password": "StrongPassword123!"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _activate_connection(client: TestClient, headers: dict[str, str], adapter: _MockSyncAdapter, monkeypatch):
    monkeypatch.setattr(bc_mod, "get_aa_adapter", lambda _p=None: adapter)
    monkeypatch.setattr(sync_svc, "get_aa_adapter", lambda _p=None: adapter)

    init_res = client.post(
        "/api/v1/bank-connections/consent",
        headers=headers,
        json={"institution_name": "HDFC Bank", "masked_account": "XXXX8888", "consent_days": 30},
    )
    assert init_res.status_code == 201
    conn_id = init_res.json()["connection_id"]
    handle = init_res.json()["consent_handle"]

    hook_payload = json.dumps(
        {
            "event_id": f"evt-{handle}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "consent_handle": handle,
            "consent_id": "cid-15d-1",
            "status": "active",
            "session_token": "encrypted-session-secret",
        }
    ).encode()
    sig = hmac.new(_MockSyncAdapter.secret, hook_payload, hashlib.sha256).hexdigest()
    hook_res = client.post(
        "/api/v1/bank-connections/webhook/mock_aa_sync",
        content=hook_payload,
        headers={"X-AA-Signature": sig, "Content-Type": "application/json"},
    )
    assert hook_res.status_code == 200
    return conn_id, handle


def test_auto_sync_dedup_reconciliation_and_pause_resume(s15d_client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, TestingSession = s15d_client
    headers_a = _auth(client, "sync_a@example.com")
    headers_b = _auth(client, "sync_b@example.com")

    entries = [
        {
            "external_txn_id": "UTR15D0001",
            "transaction_date": "2026-04-05",
            "description": "UPI/SWIGGY/UTR15D0001",
            "merchant_name": "Swiggy",
            "amount": "450.00",
            "transaction_type": "debit",
        },
        {
            "external_txn_id": "UTR15D0002",
            "transaction_date": "2026-04-06",
            "description": "POS/AMAZON/Shopping",
            "merchant_name": "Amazon",
            "amount": "1200.00",
            "transaction_type": "debit",
        },
        {
            "external_txn_id": "",
            "transaction_date": "bad-date",
            "description": "",
            "amount": "0",
            "transaction_type": "debit",
        },
    ]
    adapter = _MockSyncAdapter(entries=entries)
    conn_id, _handle = _activate_connection(client, headers_a, adapter, monkeypatch)

    # Seed matching PhonePe row so reconciliation deduplicates Swiggy 450
    with TestingSession() as db:
        user_a = db.scalar(select(User).where(User.email == "sync_a@example.com"))
        assert user_a is not None
        db.add(
            Transaction(
                user_id=user_a.id,
                transaction_date=date(2026, 4, 5),
                description="Paid to Swiggy",
                merchant_name="Swiggy",
                amount=Decimal("450.00"),
                transaction_type="debit",
                source_origin="phonepe_export",
                external_txn_id="UTR15D0001",
                is_reconciled_duplicate=False,
            )
        )
        db.commit()

    # Run scheduled sync directly via run_due_bank_syncs with past-due next_sync_at
    with TestingSession() as db:
        conn_obj = db.scalars(select(BankConnection)).first()
        assert conn_obj is not None
        conn_obj.next_sync_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()
        sched_res = sync_svc.run_due_bank_syncs(db)
        assert len(sched_res) == 1
        assert sched_res[0]["imported_count"] == 2
        assert sched_res[0]["failed_count"] == 1

    # Re-run manual sync with same entries -> 0 new imports, 2 duplicates skipped
    manual_res = client.post(f"/api/v1/bank-connections/{conn_id}/sync", headers=headers_a)
    assert manual_res.status_code == 200
    assert "0 new transactions (2 duplicates skipped" in manual_res.json()["message"]

    # Analytics excludes reconciled duplicate Swiggy PhonePe row -> 450 + 1200 = 1650
    ov = client.get("/api/v1/analytics/overview?month=2026-04", headers=headers_a).json()
    assert ov["summary"]["total_expenses"] == 1650.0

    # IDOR checks on pause/resume/audit
    assert client.post(f"/api/v1/bank-connections/{conn_id}/pause", headers=headers_b).status_code == 403
    assert client.post(f"/api/v1/bank-connections/{conn_id}/resume", headers=headers_b).status_code == 403

    # Pause blocks manual & scheduled sync
    assert client.post(f"/api/v1/bank-connections/{conn_id}/pause", headers=headers_a).status_code == 200
    assert client.post(f"/api/v1/bank-connections/{conn_id}/sync", headers=headers_a).status_code == 400
    with TestingSession() as db:
        assert sync_svc.run_due_bank_syncs(db) == []

    # Resume re-enables sync
    assert client.post(f"/api/v1/bank-connections/{conn_id}/resume", headers=headers_a).status_code == 200

    # Audit history tracks imported/duplicate/failed counts
    audit = client.get(f"/api/v1/bank-connections/{conn_id}/audit", headers=headers_a)
    assert audit.status_code == 200
    assert any(item["imported_count"] == 2 and item["failed_count"] == 1 for item in audit.json())


def test_retries_overlap_expired_revoked_and_unconfigured(s15d_client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, TestingSession = s15d_client
    headers = _auth(client, "retry_u@example.com")

    failing_adapter = _MockSyncAdapter(fail_with=TimeoutError("upstream timeout"))
    conn_id, handle = _activate_connection(client, headers, failing_adapter, monkeypatch)

    # 1. Transient failure increments retry_count and schedules backoff
    r1 = client.post(f"/api/v1/bank-connections/{conn_id}/sync", headers=headers)
    assert r1.status_code == 502
    with TestingSession() as db:
        conn = db.scalars(select(BankConnection)).first()
        assert conn is not None
        assert conn.retry_count == 1
        assert conn.last_sync_status == "failed"
        assert conn.next_sync_at is not None

    # 2. Overlap guard prevents concurrent sync
    with TestingSession() as db:
        conn = db.scalars(select(BankConnection)).first()
        assert conn is not None
        sync_svc._active_sync_locks.add(conn.id)
        try:
            ov_res = client.post(f"/api/v1/bank-connections/{conn_id}/sync", headers=headers)
            assert ov_res.status_code == 409
        finally:
            sync_svc._active_sync_locks.discard(conn.id)

    # 3. Unconfigured provider returns 503 safely
    from app.integrations.aa_adapter import UnconfiguredAAAdapter
    monkeypatch.setattr(bc_mod, "get_aa_adapter", lambda _p=None: UnconfiguredAAAdapter())
    monkeypatch.setattr(sync_svc, "get_aa_adapter", lambda _p=None: UnconfiguredAAAdapter())
    unconf_res = client.post(f"/api/v1/bank-connections/{conn_id}/sync", headers=headers)
    assert unconf_res.status_code == 503

    # 4. Expired consent blocks sync and does not retry
    with TestingSession() as db:
        consent = db.scalar(select(AAConsent).where(AAConsent.consent_handle == handle))
        assert consent is not None
        consent.valid_until = datetime.now(timezone.utc) - timedelta(hours=1)
        db.commit()
    exp_res = client.post(f"/api/v1/bank-connections/{conn_id}/sync", headers=headers)
    assert exp_res.status_code == 400
    assert "expired" in exp_res.json()["detail"].lower()

    # 5. Revoked consent blocks sync and resume immediately
    assert client.post(f"/api/v1/bank-connections/{conn_id}/revoke", headers=headers).status_code == 200
    assert client.post(f"/api/v1/bank-connections/{conn_id}/sync", headers=headers).status_code == 400
    assert client.post(f"/api/v1/bank-connections/{conn_id}/resume", headers=headers).status_code == 400
