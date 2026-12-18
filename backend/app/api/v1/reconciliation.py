"""Protected Stage 15C bank-to-UPI reconciliation endpoints."""

from typing import Annotated, Any, Dict, List, Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ensure_resource_owner, get_current_user
from app.db.session import get_db
from app.models.reconciliation_match import ReconciliationMatch
from app.models.transaction import Transaction
from app.models.user import User
from app.services.reconciliation_service import (
    resolve_reconciliation_match,
    run_reconciliation,
)

router = APIRouter(prefix="/reconciliation", tags=["Reconciliation"])


class ReconciliationResolveRequest(BaseModel):
    action: Literal["confirm_duplicate", "keep_separate"]


def _txn_summary(txn: Transaction) -> Dict[str, Any]:
    return {
        "id": str(txn.id),
        "transaction_date": txn.transaction_date.isoformat(),
        "description": txn.description,
        "merchant_name": txn.merchant_name,
        "amount": float(txn.amount),
        "transaction_type": txn.transaction_type,
        "source_origin": txn.source_origin,
        "reference_id": txn.external_txn_id or txn.reference_id,
    }


@router.post("/run")
def trigger_reconciliation(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Dict[str, Any]:
    """Run Tier 1 & Tier 2 bank-to-UPI reconciliation for the authenticated user."""
    return run_reconciliation(db, current_user.id)


@router.get("/pending")
def list_pending_reconciliations(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> List[Dict[str, Any]]:
    """List uncertain bank-vs-UPI matches awaiting manual user review."""
    matches = list(
        db.scalars(
            select(ReconciliationMatch)
            .where(
                ReconciliationMatch.user_id == current_user.id,
                ReconciliationMatch.status == "pending_review",
            )
            .order_by(ReconciliationMatch.created_at.desc())
        ).all()
    )
    items: List[Dict[str, Any]] = []
    for m in matches:
        bank = db.get(Transaction, m.bank_transaction_id)
        upi = db.get(Transaction, m.upi_transaction_id)
        if bank is None or upi is None or bank.is_deleted or upi.is_deleted:
            continue
        items.append(
            {
                "id": str(m.id),
                "match_confidence": m.match_confidence,
                "match_reason": m.match_reason,
                "status": m.status,
                "bank_transaction": _txn_summary(bank),
                "upi_transaction": _txn_summary(upi),
            }
        )
    return items


@router.post("/{match_id}/resolve")
def resolve_reconciliation(
    match_id: uuid.UUID,
    payload: ReconciliationResolveRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Dict[str, Any]:
    """Confirm duplicate or keep both transactions separate without deleting originals."""
    match = db.get(ReconciliationMatch, match_id)
    ensure_resource_owner(match, current_user)
    assert match is not None
    try:
        updated = resolve_reconciliation_match(db, match, payload.action)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return {
        "id": str(updated.id),
        "status": updated.status,
        "resolved_at": updated.resolved_at.isoformat() if updated.resolved_at else None,
    }
