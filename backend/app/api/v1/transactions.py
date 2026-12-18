"""Protected transaction history, search/filter, edit, soft-delete, restore, and summary endpoints."""

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import math
import uuid
from typing import Annotated, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import ensure_resource_owner, get_current_user
from app.db.session import get_db
from app.models.payment_source import PaymentSource
from app.models.statement import Statement
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.transaction import (
    CategoryBreakdownItem,
    ManualTransactionCreate,
    TransactionListResponse,
    TransactionResponse,
    TransactionSummaryResponse,
    TransactionUpdateRequest,
)
from app.services.categorizer import categorize_transaction_rule_based
from app.services.deduplication import compute_dedup_hash

router = APIRouter(prefix="/transactions", tags=["Transactions"])


def _serialize_transaction(
    txn: Transaction,
    statement_map: Dict[uuid.UUID, str],
    source_map: Dict[uuid.UUID, str],
) -> TransactionResponse:
    """Build TransactionResponse enriched with import_source and payment_source_name."""
    base = TransactionResponse.model_validate(txn)
    if txn.statement_id and txn.statement_id in statement_map:
        base.import_source = statement_map[txn.statement_id]
    elif txn.statement_id:
        base.import_source = "Statement Import"
    else:
        base.import_source = "Manual Entry"

    if txn.payment_source_id and txn.payment_source_id in source_map:
        base.payment_source_name = source_map[txn.payment_source_id]
    return base


def _load_lookup_maps(
    db: Session, user_id: uuid.UUID
) -> tuple[Dict[uuid.UUID, str], Dict[uuid.UUID, str]]:
    """Fetch statement filenames and payment source names for the user."""
    stmt_rows = db.execute(
        select(Statement.id, Statement.original_filename).where(
            Statement.user_id == user_id
        )
    ).all()
    src_rows = db.execute(
        select(PaymentSource.id, PaymentSource.source_name).where(
            PaymentSource.user_id == user_id
        )
    ).all()
    return dict(stmt_rows), dict(src_rows)


@router.get("/summary", response_model=TransactionSummaryResponse)
def get_transaction_summary(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> TransactionSummaryResponse:
    """Compute income, expenses, savings, refunds, and transfers excluding deleted rows."""
    all_txns = db.scalars(
        select(Transaction).where(Transaction.user_id == current_user.id)
    ).all()

    active_txns = [t for t in all_txns if not t.is_deleted]
    deleted_count = sum(1 for t in all_txns if t.is_deleted)

    total_income = Decimal("0.00")
    gross_expenses = Decimal("0.00")
    refunds_total = Decimal("0.00")
    transfers_total = Decimal("0.00")

    cat_totals: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    monthly_map: Dict[str, Dict[str, Decimal]] = defaultdict(
        lambda: {"income": Decimal("0.00"), "expense": Decimal("0.00")}
    )

    for txn in active_txns:
        amt = Decimal(txn.amount)
        month_key = txn.transaction_date.strftime("%Y-%m")

        if txn.transaction_nature == "transfer" or txn.category == "Transfers":
            transfers_total += amt
            continue

        if txn.transaction_nature in ("refund", "reversal"):
            if txn.transaction_type == "credit":
                refunds_total += amt
                # Offset category expense when refund belongs to a spending category
                if txn.category != "Other":
                    cat_totals[txn.category] -= amt
            continue

        if txn.transaction_type == "credit":
            total_income += amt
            monthly_map[month_key]["income"] += amt
        else:
            gross_expenses += amt
            cat_totals[txn.category] += amt
            monthly_map[month_key]["expense"] += amt

    net_expenses = max(Decimal("0.00"), gross_expenses - refunds_total)
    net_savings = total_income - net_expenses

    breakdown = [
        CategoryBreakdownItem(category=cat, total=max(Decimal("0.00"), val))
        for cat, val in sorted(
            cat_totals.items(), key=lambda item: item[1], reverse=True
        )
        if val > Decimal("0.00")
    ]

    monthly_series = [
        {
            "month": month,
            "income": float(vals["income"]),
            "expense": float(vals["expense"]),
        }
        for month, vals in sorted(monthly_map.items())
    ]

    return TransactionSummaryResponse(
        total_income=total_income.quantize(Decimal("0.01")),
        total_expenses=net_expenses.quantize(Decimal("0.01")),
        net_savings=net_savings.quantize(Decimal("0.01")),
        refunds_total=refunds_total.quantize(Decimal("0.01")),
        transfers_total=transfers_total.quantize(Decimal("0.01")),
        active_count=len(active_txns),
        deleted_count=deleted_count,
        category_breakdown=breakdown,
        monthly_series=monthly_series,
    )


@router.get("", response_model=TransactionListResponse)
def list_transactions(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    search: Optional[str] = Query(default=None, max_length=150),
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    transaction_type: Optional[Literal["debit", "credit"]] = Query(default=None),
    category: Optional[str] = Query(default=None, max_length=80),
    payment_source_id: Optional[uuid.UUID] = Query(default=None),
    transaction_nature: Optional[str] = Query(default=None, max_length=30),
    include_deleted: bool = Query(default=False),
    sort_by: Literal["date", "amount"] = Query(default="date"),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> TransactionListResponse:
    """List, search, filter, sort, and paginate transactions for current_user."""
    conditions = [Transaction.user_id == current_user.id]

    if not include_deleted:
        conditions.append(Transaction.is_deleted.is_(False))
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        conditions.append(
            or_(
                Transaction.description.ilike(pattern),
                Transaction.merchant_name.ilike(pattern),
            )
        )
    if date_from is not None:
        conditions.append(Transaction.transaction_date >= date_from)
    if date_to is not None:
        conditions.append(Transaction.transaction_date <= date_to)
    if transaction_type is not None:
        conditions.append(Transaction.transaction_type == transaction_type)
    if category is not None and category.strip():
        conditions.append(Transaction.category == category.strip())
    if payment_source_id is not None:
        conditions.append(Transaction.payment_source_id == payment_source_id)
    if transaction_nature is not None and transaction_nature.strip():
        conditions.append(Transaction.transaction_nature == transaction_nature.strip())

    total = db.scalar(select(func.count(Transaction.id)).where(*conditions)) or 0
    total_pages = max(1, math.ceil(total / page_size))

    sort_col = (
        Transaction.amount if sort_by == "amount" else Transaction.transaction_date
    )
    order_fn = asc if sort_order == "asc" else desc

    rows = db.scalars(
        select(Transaction)
        .where(*conditions)
        .order_by(order_fn(sort_col), desc(Transaction.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    stmt_map, src_map = _load_lookup_maps(db, current_user.id)
    items = [_serialize_transaction(r, stmt_map, src_map) for r in rows]

    return TransactionListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.post(
    "/manual",
    response_model=TransactionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_manual_transaction(
    payload: ManualTransactionCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> TransactionResponse:
    """Create a validated manual transaction with rule-based categorization fallback."""
    if payload.payment_source_id is not None:
        ps = db.get(PaymentSource, payload.payment_source_id)
        ensure_resource_owner(ps, current_user)

    if payload.debit is not None and payload.debit > 0:
        txn_type = "debit"
        amount = payload.debit.quantize(Decimal("0.01"))
    else:
        txn_type = "credit"
        assert payload.credit is not None
        amount = payload.credit.quantize(Decimal("0.01"))

    txn_dt = (
        payload.transaction_date
        if payload.transaction_date.tzinfo
        else payload.transaction_date.replace(tzinfo=timezone.utc)
    )
    balance_val = (
        payload.balance.quantize(Decimal("0.01"))
        if payload.balance is not None
        else None
    )

    if payload.category:
        assigned_category = payload.category
        is_locked = True
    else:
        assigned_category = categorize_transaction_rule_based(
            description=payload.description,
            merchant_name=payload.merchant_name,
            transaction_type=txn_type,
            transaction_nature=payload.transaction_nature,
        )
        is_locked = False

    dedup_hash = compute_dedup_hash(
        user_id=current_user.id,
        transaction_date_iso=txn_dt.isoformat(),
        description=payload.description.strip(),
        amount=str(amount),
        transaction_type=txn_type,
        balance=str(balance_val) if balance_val is not None else None,
    )

    txn = Transaction(
        user_id=current_user.id,
        payment_source_id=payload.payment_source_id,
        transaction_date=txn_dt,
        description=payload.description.strip(),
        original_description=payload.description.strip(),
        source_origin="manual",
        merchant_name=(
            payload.merchant_name.strip()[:150] if payload.merchant_name else None
        ),
        amount=amount,
        balance=balance_val,
        transaction_type=txn_type,
        transaction_nature=payload.transaction_nature,
        currency=current_user.default_currency,
        category=assigned_category,
        is_category_locked=is_locked,
        reference_id=(
            payload.reference_id.strip()[:120] if payload.reference_id else None
        ),
        dedup_hash=dedup_hash,
    )
    db.add(txn)
    db.commit()
    db.refresh(txn)
    stmt_map, src_map = _load_lookup_maps(db, current_user.id)
    return _serialize_transaction(txn, stmt_map, src_map)


@router.get("/{transaction_id}", response_model=TransactionResponse)
def get_transaction_detail(
    transaction_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> TransactionResponse:
    """Retrieve full details for a single owned transaction."""
    txn = db.get(Transaction, transaction_id)
    ensure_resource_owner(txn, current_user)
    assert txn is not None
    stmt_map, src_map = _load_lookup_maps(db, current_user.id)
    return _serialize_transaction(txn, stmt_map, src_map)


@router.patch("/{transaction_id}", response_model=TransactionResponse)
def update_transaction(
    transaction_id: uuid.UUID,
    payload: TransactionUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> TransactionResponse:
    """Edit transaction fields, preserve original description, and lock manual category."""
    txn = db.get(Transaction, transaction_id)
    ensure_resource_owner(txn, current_user)
    assert txn is not None

    if payload.description is not None:
        new_desc = payload.description.strip()
        if txn.original_description is None and new_desc != txn.description:
            txn.original_description = txn.description
        txn.description = new_desc

    if payload.merchant_name is not None:
        txn.merchant_name = payload.merchant_name.strip()[:150] or None

    if payload.transaction_date is not None:
        dt = payload.transaction_date
        txn.transaction_date = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)

    if payload.debit is not None and payload.debit > 0:
        txn.transaction_type = "debit"
        txn.amount = payload.debit.quantize(Decimal("0.01"))
    elif payload.credit is not None and payload.credit > 0:
        txn.transaction_type = "credit"
        txn.amount = payload.credit.quantize(Decimal("0.01"))
    else:
        if payload.amount is not None:
            txn.amount = payload.amount.quantize(Decimal("0.01"))
        if payload.transaction_type is not None:
            txn.transaction_type = payload.transaction_type

    if payload.transaction_nature is not None:
        txn.transaction_nature = payload.transaction_nature

    if payload.balance is not None:
        txn.balance = payload.balance.quantize(Decimal("0.01"))

    if payload.category is not None:
        txn.category = payload.category
        txn.is_category_locked = True

    txn.last_modified_at = datetime.now(timezone.utc)
    txn.dedup_hash = compute_dedup_hash(
        user_id=current_user.id,
        transaction_date_iso=txn.transaction_date.isoformat(),
        description=txn.description,
        amount=str(txn.amount),
        transaction_type=txn.transaction_type,
        balance=str(txn.balance) if txn.balance is not None else None,
    )

    db.commit()
    db.refresh(txn)
    stmt_map, src_map = _load_lookup_maps(db, current_user.id)
    return _serialize_transaction(txn, stmt_map, src_map)


@router.delete("/{transaction_id}", response_model=TransactionResponse)
def soft_delete_transaction(
    transaction_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> TransactionResponse:
    """Reversibly soft-delete a transaction without physically removing it."""
    txn = db.get(Transaction, transaction_id)
    ensure_resource_owner(txn, current_user)
    assert txn is not None

    if txn.is_deleted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Transaction is already deleted.",
        )

    now = datetime.now(timezone.utc)
    txn.is_deleted = True
    txn.deleted_at = now
    txn.last_modified_at = now
    db.commit()
    db.refresh(txn)
    stmt_map, src_map = _load_lookup_maps(db, current_user.id)
    return _serialize_transaction(txn, stmt_map, src_map)


@router.post("/{transaction_id}/restore", response_model=TransactionResponse)
def restore_transaction(
    transaction_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> TransactionResponse:
    """Restore a previously soft-deleted transaction."""
    txn = db.get(Transaction, transaction_id)
    ensure_resource_owner(txn, current_user)
    assert txn is not None

    if not txn.is_deleted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Transaction is not deleted.",
        )

    txn.is_deleted = False
    txn.deleted_at = None
    txn.last_modified_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(txn)
    stmt_map, src_map = _load_lookup_maps(db, current_user.id)
    return _serialize_transaction(txn, stmt_map, src_map)
