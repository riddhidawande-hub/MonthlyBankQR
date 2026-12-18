"""Secure automatic & manual bank synchronization service with bounded retries and dedup."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import logging
from typing import Any, Dict, List, Optional, Set
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.encryption import decrypt_secret, validate_encryption_ready
from app.core.logging_config import sanitize_log_text
from app.integrations.aa_adapter import (
    AccountAggregatorAdapter,
    ProviderNotConfiguredError,
    get_aa_adapter,
)
from app.models.aa_consent import AAConsent
from app.models.bank_connection import BankConnection
from app.models.sync_audit_log import SyncAuditLog
from app.models.transaction import Transaction
from app.services.categorizer import categorize_transaction_rule_based
from app.services.deduplication import compute_dedup_hash
from app.services.reconciliation_service import run_reconciliation
from app.services.transaction_normalizer import (
    detect_transaction_nature,
    parse_decimal_amount,
    parse_transaction_date,
)

logger = logging.getLogger(__name__)
IST_TZ = ZoneInfo("Asia/Kolkata")
MAX_SYNC_RETRIES = 3
DEFAULT_SYNC_INTERVAL_HOURS = 24

# In-process overlap guard (complemented by PostgreSQL advisory lock)
_active_sync_locks: Set[uuid.UUID] = set()


def compute_next_sync_ist(
    from_dt: Optional[datetime] = None,
    delay_minutes: Optional[int] = None,
) -> datetime:
    """Compute next scheduled sync timestamp in Asia/Kolkata (stored as UTC)."""
    base = from_dt or datetime.now(IST_TZ)
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    ist_now = base.astimezone(IST_TZ)
    if delay_minutes is not None:
        return (ist_now + timedelta(minutes=delay_minutes)).astimezone(timezone.utc)
    return (ist_now + timedelta(hours=DEFAULT_SYNC_INTERVAL_HOURS)).astimezone(timezone.utc)


def _acquire_connection_lock(db: Session, connection_id: uuid.UUID) -> bool:
    if connection_id in _active_sync_locks:
        return False
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        locked = db.scalar(
            select(text("pg_try_advisory_lock(hashtext(:k))")),
            {"k": f"bank_sync_{connection_id}"},
        )
        if not locked:
            return False
    _active_sync_locks.add(connection_id)
    return True


def _release_connection_lock(db: Session, connection_id: uuid.UUID) -> None:
    _active_sync_locks.discard(connection_id)
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        try:
            db.execute(
                select(text("pg_advisory_unlock(hashtext(:k))")),
                {"k": f"bank_sync_{connection_id}"},
            )
        except Exception:
            pass


def _latest_consent(db: Session, connection_id: uuid.UUID) -> Optional[AAConsent]:
    return db.scalar(
        select(AAConsent)
        .where(AAConsent.connection_id == connection_id)
        .order_by(AAConsent.created_at.desc())
        .limit(1)
    )


def sync_bank_connection_records(
    db: Session,
    conn: BankConnection,
    *,
    trigger_type: str = "manual",
    now: Optional[datetime] = None,
    adapter: Optional[AccountAggregatorAdapter] = None,
) -> Dict[str, Any]:
    """Synchronize one bank connection safely with consent, overlap, retry, and dedup guards."""
    now_utc = (now or datetime.now(timezone.utc))
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)

    if not _acquire_connection_lock(db, conn.id):
        return {
            "connection_id": str(conn.id),
            "status": "skipped",
            "error_category": "overlap_prevented",
            "message": "Synchronization is already in progress for this bank connection.",
            "fetched_count": 0,
            "imported_count": 0,
            "duplicate_count": 0,
            "failed_count": 0,
            "retry_count": conn.retry_count,
        }

    try:
        if conn.is_sync_paused:
            conn.last_sync_status = "paused"
            db.add(
                SyncAuditLog(
                    user_id=conn.user_id,
                    connection_id=conn.id,
                    trigger_type=trigger_type,
                    status="failed",
                    error_category="sync_paused",
                    retry_count=conn.retry_count,
                    error_summary="Synchronization is paused by user.",
                )
            )
            db.commit()
            return {
                "connection_id": str(conn.id),
                "status": "paused",
                "error_category": "sync_paused",
                "message": "Synchronization is paused by user.",
                "fetched_count": 0,
                "imported_count": 0,
                "duplicate_count": 0,
                "failed_count": 0,
                "retry_count": conn.retry_count,
            }

        consent = _latest_consent(db, conn.id)
        if consent is None or consent.status == "revoked" or conn.status == "revoked":
            conn.status = "revoked"
            conn.last_sync_status = "failed"
            conn.last_sync_error = "Customer consent has been revoked."
            db.add(
                SyncAuditLog(
                    user_id=conn.user_id,
                    connection_id=conn.id,
                    trigger_type=trigger_type,
                    status="failed",
                    error_category="consent_revoked",
                    retry_count=conn.retry_count,
                    error_summary=conn.last_sync_error,
                )
            )
            db.commit()
            return {
                "connection_id": str(conn.id),
                "status": "failed",
                "error_category": "consent_revoked",
                "message": conn.last_sync_error,
                "fetched_count": 0,
                "imported_count": 0,
                "duplicate_count": 0,
                "failed_count": 0,
                "retry_count": conn.retry_count,
            }

        if consent.valid_until is not None:
            vu = consent.valid_until if consent.valid_until.tzinfo else consent.valid_until.replace(tzinfo=timezone.utc)
            if vu <= now_utc or consent.status == "expired":
                consent.status = "expired"
                conn.status = "expired"
                conn.last_sync_status = "failed"
                conn.last_sync_error = "Customer consent has expired. Please renew consent."
                db.add(
                    SyncAuditLog(
                        user_id=conn.user_id,
                        connection_id=conn.id,
                        trigger_type=trigger_type,
                        status="failed",
                        error_category="consent_expired",
                        retry_count=conn.retry_count,
                        error_summary=conn.last_sync_error,
                    )
                )
                db.commit()
                return {
                    "connection_id": str(conn.id),
                    "status": "failed",
                    "error_category": "consent_expired",
                    "message": conn.last_sync_error,
                    "fetched_count": 0,
                    "imported_count": 0,
                    "duplicate_count": 0,
                    "failed_count": 0,
                    "retry_count": conn.retry_count,
                }

        if consent.status != "active":
            msg = "Bank connection does not have an active customer consent."
            conn.last_sync_status = "failed"
            conn.last_sync_error = msg
            db.add(
                SyncAuditLog(
                    user_id=conn.user_id,
                    connection_id=conn.id,
                    trigger_type=trigger_type,
                    status="failed",
                    error_category="consent_invalid",
                    retry_count=conn.retry_count,
                    error_summary=msg,
                )
            )
            db.commit()
            return {
                "connection_id": str(conn.id),
                "status": "failed",
                "error_category": "consent_invalid",
                "message": msg,
                "fetched_count": 0,
                "imported_count": 0,
                "duplicate_count": 0,
                "failed_count": 0,
                "retry_count": conn.retry_count,
            }

        # Decrypt stored provider token strictly in-memory if present (never logged)
        if consent.encrypted_token_blob:
            validate_encryption_ready(required=True)
            _ = decrypt_secret(consent.encrypted_token_blob)

        adapter = adapter or get_aa_adapter(conn.provider)
        date_from = conn.last_synced_at or (now_utc - timedelta(days=30))
        try:
            session_id = adapter.create_fi_session(
                consent.consent_id or consent.consent_handle,
                date_from,
                now_utc,
            )
            raw_entries = adapter.fetch_fi_data(session_id)
        except ProviderNotConfiguredError as exc:
            err_msg = sanitize_log_text(str(exc))
            conn.last_sync_status = "provider_not_configured"
            conn.last_sync_error = err_msg
            db.add(
                SyncAuditLog(
                    user_id=conn.user_id,
                    connection_id=conn.id,
                    trigger_type=trigger_type,
                    status="failed",
                    error_category="provider_not_configured",
                    retry_count=conn.retry_count,
                    error_summary=err_msg,
                )
            )
            db.commit()
            return {
                "connection_id": str(conn.id),
                "status": "provider_not_configured",
                "error_category": "provider_not_configured",
                "message": err_msg,
                "fetched_count": 0,
                "imported_count": 0,
                "duplicate_count": 0,
                "failed_count": 0,
                "retry_count": conn.retry_count,
            }
        except Exception as exc:
            err_cat = "network_error" if isinstance(exc, (TimeoutError, ConnectionError, OSError)) else "provider_error"
            err_msg = sanitize_log_text(f"{type(exc).__name__}: {exc}")
            conn.retry_count = min(conn.retry_count + 1, MAX_SYNC_RETRIES + 1)
            conn.last_sync_status = "failed"
            conn.last_sync_error = err_msg
            if conn.retry_count <= MAX_SYNC_RETRIES:
                backoff_minutes = 2 ** conn.retry_count  # 2, 4, 8 minutes
                conn.next_sync_at = compute_next_sync_ist(now_utc, delay_minutes=backoff_minutes)
            else:
                conn.next_sync_at = compute_next_sync_ist(now_utc)
            db.add(
                SyncAuditLog(
                    user_id=conn.user_id,
                    connection_id=conn.id,
                    trigger_type=trigger_type,
                    status="failed",
                    error_category=err_cat,
                    retry_count=conn.retry_count,
                    error_summary=err_msg,
                )
            )
            db.commit()
            return {
                "connection_id": str(conn.id),
                "status": "failed",
                "error_category": err_cat,
                "message": err_msg,
                "fetched_count": 0,
                "imported_count": 0,
                "duplicate_count": 0,
                "failed_count": 0,
                "retry_count": conn.retry_count,
            }

        imported = 0
        duplicates = 0
        failed_rows = 0

        for entry in raw_entries:
            ext_id = str(entry.get("external_txn_id") or entry.get("reference_id") or "").strip()[:120] or None
            parsed_dt = parse_transaction_date(entry.get("transaction_date"))
            amt = parse_decimal_amount(entry.get("amount"))
            txn_type = str(entry.get("transaction_type") or "").strip().lower()
            desc = str(entry.get("description") or "").strip()
            if parsed_dt is None or amt is None or amt <= 0 or txn_type not in ("debit", "credit") or not desc:
                failed_rows += 1
                continue

            bal = parse_decimal_amount(entry.get("balance"))
            dedup_hash = compute_dedup_hash(
                user_id=conn.user_id,
                transaction_date_iso=parsed_dt.isoformat(),
                description=desc,
                amount=str(amt),
                transaction_type=txn_type,
                balance=str(bal) if bal is not None else None,
            )

            if ext_id:
                exists_ext = db.scalar(
                    select(Transaction.id).where(
                        Transaction.user_id == conn.user_id,
                        Transaction.external_txn_id == ext_id,
                        Transaction.source_origin.in_(("aa_bank_sync", "statement_upload")),
                    )
                )
                if exists_ext is not None:
                    duplicates += 1
                    continue

            exists_hash = db.scalar(
                select(Transaction.id).where(
                    Transaction.user_id == conn.user_id,
                    Transaction.dedup_hash == dedup_hash,
                )
            )
            if exists_hash is not None:
                duplicates += 1
                continue

            merchant = str(entry.get("merchant_name") or "").strip()[:150] or None
            nature = detect_transaction_nature(desc)
            category = categorize_transaction_rule_based(
                description=desc,
                merchant_name=merchant,
                transaction_type=txn_type,
                transaction_nature=nature,
            )

            db.add(
                Transaction(
                    user_id=conn.user_id,
                    payment_source_id=conn.payment_source_id,
                    transaction_date=parsed_dt,
                    description=desc,
                    original_description=desc,
                    merchant_name=merchant,
                    amount=Decimal(amt),
                    balance=Decimal(bal) if bal is not None else None,
                    transaction_type=txn_type,
                    transaction_nature=nature,
                    currency=str(entry.get("currency") or "INR")[:10],
                    category=category,
                    reference_id=ext_id,
                    external_txn_id=ext_id,
                    dedup_hash=dedup_hash,
                    source_origin="aa_bank_sync",
                    is_reconciled_duplicate=False,
                )
            )
            imported += 1

        conn.last_synced_at = now_utc
        conn.next_sync_at = compute_next_sync_ist(now_utc)
        conn.last_sync_status = "succeeded"
        conn.last_sync_error = None
        conn.retry_count = 0

        db.add(
            SyncAuditLog(
                user_id=conn.user_id,
                connection_id=conn.id,
                trigger_type=trigger_type,
                status="succeeded",
                fetched_count=len(raw_entries),
                imported_count=imported,
                duplicate_count=duplicates,
                failed_count=failed_rows,
                retry_count=0,
            )
        )
        db.commit()

        if imported > 0:
            run_reconciliation(db, conn.user_id)

        return {
            "connection_id": str(conn.id),
            "status": "succeeded",
            "error_category": None,
            "message": f"Synchronized {imported} new transactions ({duplicates} duplicates skipped, {failed_rows} invalid).",
            "fetched_count": len(raw_entries),
            "imported_count": imported,
            "duplicate_count": duplicates,
            "failed_count": failed_rows,
            "retry_count": 0,
        }
    finally:
        _release_connection_lock(db, conn.id)


def run_due_bank_syncs(db: Session, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Run scheduled synchronization for all eligible, non-paused, due bank connections."""
    now_utc = now or datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)

    candidates = list(
        db.scalars(
            select(BankConnection).where(
                BankConnection.status == "active",
                BankConnection.is_sync_paused.is_(False),
                BankConnection.retry_count <= MAX_SYNC_RETRIES,
            )
        ).all()
    )

    results: List[Dict[str, Any]] = []
    for conn in candidates:
        if conn.next_sync_at is not None:
            ns = conn.next_sync_at if conn.next_sync_at.tzinfo else conn.next_sync_at.replace(tzinfo=timezone.utc)
            if ns > now_utc:
                continue
        res = sync_bank_connection_records(db, conn, trigger_type="scheduler", now=now_utc)
        results.append(res)
    return results
