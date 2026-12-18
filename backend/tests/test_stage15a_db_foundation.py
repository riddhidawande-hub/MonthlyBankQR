"""Stage 15A tests: additive bank/UPI models, constraints, relationships, and Fernet encryption."""

from datetime import date, datetime, timezone
from decimal import Decimal
import uuid

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.core.encryption import (
    decrypt_secret,
    encrypt_secret,
    generate_encryption_key,
    mask_secret,
)
from app.db.base import Base
import app.models  # noqa: F401
from app.models.aa_consent import AAConsent
from app.models.bank_connection import BankConnection
from app.models.reconciliation_match import ReconciliationMatch
from app.models.sync_audit_log import SyncAuditLog
from app.models.transaction import Transaction
from app.models.user import User


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _conn_rec):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    with TestingSession() as db:
        yield db
    Base.metadata.drop_all(bind=engine)


def test_encryption_roundtrip_and_missing_key_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    key = generate_encryption_key()
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", key)
    get_settings.cache_clear()

    token = "aa-consent-session-token-xyz-999"
    encrypted = encrypt_secret(token)
    assert encrypted != token
    assert decrypt_secret(encrypted) == token
    assert mask_secret(token) == "[REDACTED]"

    monkeypatch.setenv("DATA_ENCRYPTION_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="DATA_ENCRYPTION_KEY"):
        encrypt_secret(token)
    get_settings.cache_clear()


def test_stage15a_models_relationships_and_constraints(
    db_session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", generate_encryption_key())
    get_settings.cache_clear()

    user = User(
        id=uuid.uuid4(),
        email="stage15a@example.com",
        full_name="Stage 15A User",
        hashed_password="hashed_pw",
    )
    db_session.add(user)
    db_session.flush()

    conn = BankConnection(
        user_id=user.id,
        provider="setu_aa",
        fip_id="HDFC-FIP",
        institution_name="HDFC Bank",
        masked_account="XXXX1234",
        status="pending_consent",
    )
    db_session.add(conn)
    db_session.flush()

    enc_blob = encrypt_secret("sample-aa-token-payload")
    consent = AAConsent(
        user_id=user.id,
        connection_id=conn.id,
        consent_handle="handle-001",
        purpose_code="EXPENSE_ANALYTICS",
        status="pending",
        valid_from=datetime.now(timezone.utc),
        encrypted_token_blob=enc_blob,
    )
    audit = SyncAuditLog(
        user_id=user.id,
        connection_id=conn.id,
        trigger_type="manual",
        status="succeeded",
        fetched_count=5,
        imported_count=4,
        duplicate_count=1,
    )
    db_session.add_all([consent, audit])

    bank_txn = Transaction(
        user_id=user.id,
        transaction_date=date(2026, 2, 10),
        description="UPI/SWIGGY/412345678901",
        amount=Decimal("350.00"),
        transaction_type="debit",
        source_origin="aa_bank_sync",
        external_txn_id="412345678901",
        is_reconciled_duplicate=False,
    )
    upi_txn = Transaction(
        user_id=user.id,
        transaction_date=date(2026, 2, 10),
        description="Swiggy Order",
        amount=Decimal("350.00"),
        transaction_type="debit",
        source_origin="phonepe_export",
        external_txn_id="412345678901",
        is_reconciled_duplicate=True,
    )
    db_session.add_all([bank_txn, upi_txn])
    db_session.flush()

    match = ReconciliationMatch(
        user_id=user.id,
        bank_transaction_id=bank_txn.id,
        upi_transaction_id=upi_txn.id,
        match_confidence=1.0,
        match_reason="exact_utr_match",
        status="auto_linked",
    )
    db_session.add(match)
    db_session.commit()

    db_session.refresh(user)
    assert len(user.bank_connections) == 1
    assert len(user.aa_consents) == 1
    assert len(user.sync_audit_logs) == 1
    assert len(user.reconciliation_matches) == 1
    assert decrypt_secret(user.aa_consents[0].encrypted_token_blob) == "sample-aa-token-payload"

    # Verify status CheckConstraint rejects invalid status
    bad_conn = BankConnection(
        user_id=user.id,
        provider="finvu_aa",
        fip_id="ICICI-FIP",
        institution_name="ICICI Bank",
        masked_account="XXXX5678",
        status="invalid_status",
    )
    db_session.add(bad_conn)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
    get_settings.cache_clear()
