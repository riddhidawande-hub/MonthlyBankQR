"""Stage 13 production hardening tests: sanitized logging, synthetic ML benchmark, and category lock preservation."""

from datetime import date
import logging
from decimal import Decimal
import uuid

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.core.logging_config import SensitiveDataFilter, sanitize_log_text
from app.db.base import Base
import app.models  # noqa: F401
from app.ml.categorization_model import apply_predictions_to_user_transactions, train_user_categorizer
from app.ml.synthetic_benchmark import SYNTHETIC_TRANSACTIONS, run_synthetic_benchmark
from app.models.transaction import Transaction
from app.models.user import User


def test_sanitize_log_text_redacts_secrets_and_bank_identifiers() -> None:
    raw = (
        "Authorization: Bearer abcdef1234567890xyz "
        "postgresql+psycopg://monthlybankqr_user:SuperSecretPass99@postgres:5432/monthlybankqr "
        "token=mysecretvalue123 password=letmein "
        "jwt=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NSJ9.signaturepart123 "
        "vpa=alice.kumar@okhdfcbank acct=123456789012"
    )
    cleaned = sanitize_log_text(raw)
    assert "SuperSecretPass99" not in cleaned
    assert "mysecretvalue123" not in cleaned
    assert "letmein" not in cleaned
    assert "abcdef1234567890xyz" not in cleaned
    assert "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" not in cleaned
    assert "alice.kumar@okhdfcbank" not in cleaned
    assert "123456789012" not in cleaned
    assert "[REDACTED" in cleaned


def test_sensitive_data_filter_sanitizes_log_record() -> None:
    filt = SensitiveDataFilter()
    rec = logging.LogRecord(
        name="test",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="Failed login password=%s vpa=%s",
        args=("SecretPass!", "user@ybl"),
        exc_info=None,
    )
    assert filt.filter(rec) is True
    assert "SecretPass!" not in rec.msg
    assert "user@ybl" not in rec.msg


def test_synthetic_ml_benchmark_and_leakage_check() -> None:
    report = run_synthetic_benchmark()
    assert report["is_synthetic_benchmark"] is True
    assert report["distinct_categories"] == 13
    assert report["data_leakage_overlap_count"] == 0
    assert report["train_size"] + report["test_size"] == report["total_samples"]
    assert 0.0 <= report["precision_weighted"] <= 1.0
    assert 0.0 <= report["recall_weighted"] <= 1.0
    assert 0.0 <= report["f1_weighted"] <= 1.0
    assert len(report["confusion_matrix"]["labels"]) == 13
    assert len(report["confusion_matrix"]["matrix"]) == 13


def test_manual_category_locks_preserved_after_training(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("MODEL_DIR", str(tmp_path / "models"))
    get_settings.cache_clear()

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)

    try:
        with SessionLocal() as db:
            user = User(
                id=uuid.uuid4(),
                email="locktest@example.com",
                full_name="Lock Test",
                hashed_password="hashed",
            )
            db.add(user)
            db.flush()

            # Seed synthetic transactions into isolated SQLite test DB only
            for idx, (desc, merch, ttype, cat) in enumerate(SYNTHETIC_TRANSACTIONS):
                db.add(
                    Transaction(
                        user_id=user.id,
                        transaction_date=date(2026, 1, (idx % 28) + 1),
                        description=desc,
                        merchant_name=merch,
                        amount=Decimal("100.00"),
                        transaction_type=ttype,
                        transaction_nature="standard",
                        category=cat,
                        is_category_locked=False,
                    )
                )

            locked_txn = Transaction(
                user_id=user.id,
                transaction_date=date(2026, 1, 15),
                description="UPI SWIGGY FOOD DELIVERY",
                merchant_name="Swiggy",
                amount=Decimal("500.00"),
                transaction_type="debit",
                transaction_nature="standard",
                category="Education",  # Deliberately overridden by user
                is_category_locked=True,
            )
            db.add(locked_txn)
            db.commit()

            train_res = train_user_categorizer(db, user.id)
            assert train_res["status"] == "Trained"

            apply_res = apply_predictions_to_user_transactions(db, user.id)
            assert apply_res["preserved_locked"] == 1

            db.refresh(locked_txn)
            assert locked_txn.category == "Education"
            assert locked_txn.is_category_locked is True
    finally:
        Base.metadata.drop_all(bind=engine)
        get_settings.cache_clear()
