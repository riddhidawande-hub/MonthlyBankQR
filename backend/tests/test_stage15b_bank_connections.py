"""Stage 15B tests: AccountAggregatorAdapter, encryption guard, /bank-connections APIs, IDOR, webhooks, and rate limiting."""

from datetime import datetime, timedelta, timezone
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
from app.core.encryption import decrypt_secret, generate_encryption_key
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
from app.main import app


class _MockSignedAAAdapter(AccountAggregatorAdapter):
    """Test-only adapter verifying HMAC-SHA256 webhook signatures."""

    provider_name = "mock_aa_sandbox"
    secret = b"test-webhook-signing-secret"

    def create_consent_request(self, payload: ConsentRequestPayload) -> ConsentInitiationResult:
        return ConsentInitiationResult(
            consent_handle="handle-mock-123",
            consent_url="https://sandbox.example.invalid/consent/handle-mock-123",
            provider=self.provider_name,
        )

    def verify_webhook_signature(self, headers, raw_body: bytes) -> bool:
        sig = headers.get("x-aa-signature") or headers.get("X-AA-Signature") or ""
        expected = hmac.new(self.secret, raw_body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected)

    def get_consent_status(self, consent_handle: str):
        return {"consent_handle": consent_handle, "status": "active"}

    def create_fi_session(self, consent_id: str, date_from: datetime, date_to: datetime) -> str:
        return "sess-123"

    def fetch_fi_data(self, session_id: str):
        return []

    def revoke_consent(self, consent_id: str) -> bool:
        return True


@pytest.fixture()
def bc_client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SECRET_KEY", "stage15b-test-ephemeral-signing-key-32b!")
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", generate_encryption_key())
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    get_settings.cache_clear()

    bc_mod._user_hits.clear()
    bc_mod._webhook_hits.clear()
    bc_mod._seen_webhook_events.clear()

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


def _auth_headers(client: TestClient, email: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Bank User", "password": "StrongPassword123!"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_unconfigured_provider_returns_503_and_creates_no_fake_connections(bc_client) -> None:
    client, TestingSession = bc_client
    headers = _auth_headers(client, "unconf@example.com")

    ov = client.get("/api/v1/bank-connections", headers=headers)
    assert ov.status_code == 200
    assert ov.json()["provider_configured"] is False
    assert ov.json()["provider_status"] == "Provider Not Configured"
    assert ov.json()["connections"] == []

    res = client.post(
        "/api/v1/bank-connections/consent",
        headers=headers,
        json={"institution_name": "HDFC Bank"},
    )
    assert res.status_code == 503
    assert "Provider Not Configured" in res.json()["detail"]

    with TestingSession() as db:
        assert db.scalars(select(BankConnection)).all() == []


def test_missing_encryption_key_rejected(bc_client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = bc_client
    headers = _auth_headers(client, "nokey@example.com")
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", "")
    get_settings.cache_clear()

    res = client.post(
        "/api/v1/bank-connections/consent",
        headers=headers,
        json={"institution_name": "HDFC Bank"},
    )
    assert res.status_code == 503
    assert "DATA_ENCRYPTION_KEY" in res.json()["detail"]


def test_invalid_and_valid_webhook_consent_lifecycle_idor_and_rate_limit(
    bc_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, TestingSession = bc_client
    monkeypatch.setattr(bc_mod, "get_aa_adapter", lambda _p=None: _MockSignedAAAdapter())

    headers_a = _auth_headers(client, "usera_15b@example.com")
    headers_b = _auth_headers(client, "userb_15b@example.com")

    # 1. Initiate consent
    init_res = client.post(
        "/api/v1/bank-connections/consent",
        headers=headers_a,
        json={"institution_name": "HDFC Bank", "masked_account": "XXXX4321", "consent_days": 30},
    )
    assert init_res.status_code == 201
    conn_id = init_res.json()["connection_id"]
    handle = init_res.json()["consent_handle"]

    # 2. Invalid webhook signature rejected (401)
    bad_body = json.dumps({"consent_handle": handle, "status": "active"}).encode()
    bad_hook = client.post(
        "/api/v1/bank-connections/webhook/mock_aa_sandbox",
        content=bad_body,
        headers={"X-AA-Signature": "invalid-sig", "Content-Type": "application/json"},
    )
    assert bad_hook.status_code == 401

    # 3. Valid signed webhook activates consent & encrypts session token
    payload = {
        "event_id": "evt-001",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "consent_handle": handle,
        "consent_id": "cid-999",
        "status": "active",
        "session_token": "provider-secret-session-token",
    }
    raw_body = json.dumps(payload).encode()
    sig = hmac.new(_MockSignedAAAdapter.secret, raw_body, hashlib.sha256).hexdigest()
    good_hook = client.post(
        "/api/v1/bank-connections/webhook/mock_aa_sandbox",
        content=raw_body,
        headers={"X-AA-Signature": sig, "Content-Type": "application/json"},
    )
    assert good_hook.status_code == 200
    assert good_hook.json()["consent_status"] == "active"

    # Idempotent replay check
    replay_hook = client.post(
        "/api/v1/bank-connections/webhook/mock_aa_sandbox",
        content=raw_body,
        headers={"X-AA-Signature": sig, "Content-Type": "application/json"},
    )
    assert replay_hook.status_code == 200
    assert replay_hook.json()["idempotent"] is True

    # Verify token encrypted at rest
    with TestingSession() as db:
        consent = db.scalar(select(AAConsent).where(AAConsent.consent_handle == handle))
        assert consent is not None
        assert consent.encrypted_token_blob is not None
        assert "provider-secret-session-token" not in consent.encrypted_token_blob
        assert decrypt_secret(consent.encrypted_token_blob) == "provider-secret-session-token"

    # 4. IDOR protection: User B cannot sync, revoke, or view audit
    assert client.post(f"/api/v1/bank-connections/{conn_id}/sync", headers=headers_b).status_code == 403
    assert client.post(f"/api/v1/bank-connections/{conn_id}/revoke", headers=headers_b).status_code == 403
    assert client.get(f"/api/v1/bank-connections/{conn_id}/audit", headers=headers_b).status_code == 403

    # 5. User A sync & audit succeed
    sync_res = client.post(f"/api/v1/bank-connections/{conn_id}/sync", headers=headers_a)
    assert sync_res.status_code == 200
    audit_res = client.get(f"/api/v1/bank-connections/{conn_id}/audit", headers=headers_a)
    assert audit_res.status_code == 200
    assert len(audit_res.json()) >= 3

    # 6. Expired consent rejects sync
    with TestingSession() as db:
        consent = db.scalar(select(AAConsent).where(AAConsent.consent_handle == handle))
        assert consent is not None
        consent.valid_until = datetime.now(timezone.utc) - timedelta(days=1)
        db.commit()
    exp_sync = client.post(f"/api/v1/bank-connections/{conn_id}/sync", headers=headers_a)
    assert exp_sync.status_code == 400
    assert "expired" in exp_sync.json()["detail"].lower()

    # 7. Revoke consent clears encrypted token and prevents webhook re-activation
    rev_res = client.post(f"/api/v1/bank-connections/{conn_id}/revoke", headers=headers_a)
    assert rev_res.status_code == 200
    assert rev_res.json()["consent_status"] == "revoked"
    with TestingSession() as db:
        consent = db.scalar(select(AAConsent).where(AAConsent.consent_handle == handle))
        assert consent is not None
        assert consent.encrypted_token_blob is None

    reactivate_body = json.dumps(
        {
            "event_id": "evt-002",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "consent_handle": handle,
            "status": "active",
        }
    ).encode()
    react_sig = hmac.new(_MockSignedAAAdapter.secret, reactivate_body, hashlib.sha256).hexdigest()
    assert (
        client.post(
            "/api/v1/bank-connections/webhook/mock_aa_sandbox",
            content=reactivate_body,
            headers={"X-AA-Signature": react_sig, "Content-Type": "application/json"},
        ).status_code
        == 409
    )

    # 8. Rate limiting check
    bc_mod._user_hits.clear()
    for _ in range(bc_mod._USER_ACTION_MAX):
        client.post(f"/api/v1/bank-connections/{conn_id}/revoke", headers=headers_a)
    rate_res = client.post(f"/api/v1/bank-connections/{conn_id}/revoke", headers=headers_a)
    assert rate_res.status_code == 429
