"""Bank-to-UPI transaction reconciliation engine (Tier 1 auto-link, Tier 2 review, Tier 3 separate)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import re
from typing import Any, Dict, List, Set, Tuple
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.reconciliation_match import ReconciliationMatch
from app.models.transaction import Transaction

_BANK_ORIGINS = ("statement_upload", "aa_bank_sync")
_UPI_ORIGINS = ("phonepe_export", "gpay_export")
_STOP_WORDS = frozenset({"upi", "neft", "imps", "rtgs", "pos", "paid", "to", "from", "by", "order", "payment", "transfer"})
_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")


def _extract_ref(txn: Transaction) -> str:
    return (txn.external_txn_id or txn.reference_id or "").strip().lower()


def _tokenize(text: str) -> Set[str]:
    return {t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOP_WORDS and not t.isdigit()}


def _text_similarity(bank_txn: Transaction, upi_txn: Transaction) -> float:
    b_tokens = _tokenize(f"{bank_txn.description} {bank_txn.merchant_name or ''}")
    u_tokens = _tokenize(f"{upi_txn.description} {upi_txn.merchant_name or ''}")
    if not b_tokens or not u_tokens:
        return 0.0
    inter = len(b_tokens & u_tokens)
    if inter == 0:
        return 0.0
    union = len(b_tokens | u_tokens)
    return round(inter / union, 4)


def run_reconciliation(db: Session, user_id: uuid.UUID) -> Dict[str, Any]:
    """Match bank transactions against PhonePe/GPay UPI exports without deleting originals."""
    bank_txns = list(
        db.scalars(
            select(Transaction)
            .where(
                Transaction.user_id == user_id,
                Transaction.is_deleted.is_(False),
                Transaction.is_reconciled_duplicate.is_(False),
                Transaction.source_origin.in_(_BANK_ORIGINS),
            )
            .order_by(Transaction.transaction_date.asc())
        ).all()
    )
    upi_txns = list(
        db.scalars(
            select(Transaction)
            .where(
                Transaction.user_id == user_id,
                Transaction.is_deleted.is_(False),
                Transaction.is_reconciled_duplicate.is_(False),
                Transaction.source_origin.in_(_UPI_ORIGINS),
            )
            .order_by(Transaction.transaction_date.asc())
        ).all()
    )

    existing_pairs: Set[Tuple[uuid.UUID, uuid.UUID]] = {
        (m.bank_transaction_id, m.upi_transaction_id)
        for m in db.scalars(
            select(ReconciliationMatch).where(ReconciliationMatch.user_id == user_id)
        ).all()
    }

    auto_linked = 0
    flagged_review = 0
    matched_upi_ids: Set[uuid.UUID] = set()

    # Tier 1: Exact reference/UTR + compatible amount + direction
    for bank in bank_txns:
        b_ref = _extract_ref(bank)
        if not b_ref:
            continue
        for upi in upi_txns:
            if upi.id in matched_upi_ids or (bank.id, upi.id) in existing_pairs:
                continue
            if bank.transaction_type != upi.transaction_type:
                continue
            if abs(Decimal(bank.amount) - Decimal(upi.amount)) > Decimal("0.01"):
                continue
            u_ref = _extract_ref(upi)
            ref_match = (u_ref and b_ref == u_ref) or (u_ref and u_ref in bank.description.lower()) or (b_ref in upi.description.lower())
            if ref_match:
                upi.is_reconciled_duplicate = True
                if not bank.merchant_name and upi.merchant_name:
                    bank.merchant_name = upi.merchant_name
                db.add(
                    ReconciliationMatch(
                        user_id=user_id,
                        bank_transaction_id=bank.id,
                        upi_transaction_id=upi.id,
                        match_confidence=1.0,
                        match_reason="exact_reference_match",
                        status="auto_linked",
                        resolved_at=datetime.now(timezone.utc),
                    )
                )
                existing_pairs.add((bank.id, upi.id))
                matched_upi_ids.add(upi.id)
                auto_linked += 1
                break

    # Tier 2: Amount + direction + date within 1 day + merchant/description similarity
    for bank in bank_txns:
        for upi in upi_txns:
            if upi.id in matched_upi_ids or (bank.id, upi.id) in existing_pairs:
                continue
            if bank.transaction_type != upi.transaction_type:
                continue
            if abs(Decimal(bank.amount) - Decimal(upi.amount)) > Decimal("0.01"):
                continue
            day_diff = abs((bank.transaction_date.date() - upi.transaction_date.date()).days)
            if day_diff > 1:
                continue
            sim = _text_similarity(bank, upi)
            if sim >= 0.2:
                conf = round(min(0.94, 0.70 + (0.20 * sim) + (0.04 if day_diff == 0 else 0.0)), 4)
                db.add(
                    ReconciliationMatch(
                        user_id=user_id,
                        bank_transaction_id=bank.id,
                        upi_transaction_id=upi.id,
                        match_confidence=conf,
                        match_reason=f"amount_date_similarity (day_diff={day_diff}, sim={sim:.2f})",
                        status="pending_review",
                    )
                )
                existing_pairs.add((bank.id, upi.id))
                matched_upi_ids.add(upi.id)
                flagged_review += 1
                break

    db.commit()
    return {
        "bank_candidates": len(bank_txns),
        "upi_candidates": len(upi_txns),
        "auto_linked_count": auto_linked,
        "pending_review_count": flagged_review,
    }


def resolve_reconciliation_match(
    db: Session,
    match: ReconciliationMatch,
    action: str,
) -> ReconciliationMatch:
    """Confirm duplicate (prevent double counting) or keep both transactions separate."""
    now = datetime.now(timezone.utc)
    upi_txn = db.get(Transaction, match.upi_transaction_id)
    if action == "confirm_duplicate":
        match.status = "confirmed_duplicate"
        if upi_txn is not None:
            upi_txn.is_reconciled_duplicate = True
    elif action == "keep_separate":
        match.status = "marked_distinct"
        if upi_txn is not None:
            upi_txn.is_reconciled_duplicate = False
    else:
        raise ValueError("Unsupported reconciliation resolution action.")
    match.resolved_at = now
    db.commit()
    db.refresh(match)
    return match
