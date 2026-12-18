"""Duplicate transaction detection using reference IDs and composite hashes."""

import hashlib
import uuid
from typing import List, Set

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.transaction import Transaction
from app.services.transaction_normalizer import NormalizedTransactionRow


def compute_dedup_hash(
    user_id: uuid.UUID,
    transaction_date_iso: str,
    description: str,
    amount: str,
    transaction_type: str,
    balance: str | None,
) -> str:
    """Compute a deterministic hash distinguishing same-date/same-amount distinct txns."""
    date_day = transaction_date_iso[:10]
    norm_desc = " ".join(description.lower().split())
    bal_part = balance or ""
    raw = f"{user_id}|{date_day}|{norm_desc}|{amount}|{transaction_type}|{bal_part}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def flag_duplicates(
    db: Session,
    user_id: uuid.UUID,
    rows: List[NormalizedTransactionRow],
) -> List[NormalizedTransactionRow]:
    """Flag rows that match existing user transactions or earlier rows in the same batch."""
    existing_refs: Set[str] = set(
        r
        for r in db.scalars(
            select(Transaction.reference_id).where(
                Transaction.user_id == user_id,
                Transaction.reference_id.is_not(None),
            )
        ).all()
        if r
    )
    existing_hashes: Set[str] = set(
        h
        for h in db.scalars(
            select(Transaction.dedup_hash).where(
                Transaction.user_id == user_id,
                Transaction.dedup_hash.is_not(None),
            )
        ).all()
        if h
    )

    batch_refs: Set[str] = set()
    batch_hashes: Set[str] = set()

    for row in rows:
        if not row.is_valid or not row.transaction_date or not row.amount or not row.transaction_type:
            continue

        row_hash = compute_dedup_hash(
            user_id=user_id,
            transaction_date_iso=row.transaction_date,
            description=row.description,
            amount=row.amount,
            transaction_type=row.transaction_type,
            balance=row.balance,
        )
        row.dedup_hash = row_hash

        if row.reference_id:
            if row.reference_id in existing_refs:
                row.is_duplicate = True
                row.duplicate_reason = f"Matching reference ID '{row.reference_id}' already imported."
                continue
            if row.reference_id in batch_refs:
                row.is_duplicate = True
                row.duplicate_reason = f"Duplicate reference ID '{row.reference_id}' within file."
                continue
            batch_refs.add(row.reference_id)
        else:
            if row_hash in existing_hashes:
                row.is_duplicate = True
                row.duplicate_reason = "Matches an existing transaction (date, description, amount, balance)."
                continue
            if row_hash in batch_hashes:
                row.is_duplicate = True
                row.duplicate_reason = "Duplicate row within the same statement."
                continue
            batch_hashes.add(row_hash)

    return rows
