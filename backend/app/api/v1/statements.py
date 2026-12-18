"""Protected bank/UPI statement upload, preview confirmation, and history endpoints."""

from datetime import datetime, timezone
from decimal import Decimal
import uuid
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import ensure_resource_owner, get_current_user
from app.core.config import get_settings
from app.core.rate_limit import enforce_rate_limit
from app.db.session import get_db
from app.models.payment_source import PaymentSource
from app.models.statement import Statement
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.statement import (
    PreviewTransactionItem,
    StatementConfirmRequest,
    StatementHistoryItem,
    StatementUploadResponse,
)
from app.services.deduplication import compute_dedup_hash, flag_duplicates
from app.services.statement_parser import (
    StatementUploadError,
    extract_raw_statement,
    save_secure_upload,
)
from app.services.statement_validator import build_validation_report
from app.services.transaction_normalizer import (
    normalize_rows,
    parse_decimal_amount,
    parse_transaction_date,
)

router = APIRouter(prefix="/statements", tags=["Statements"])


def _process_statement_upload(
    *,
    db: Session,
    current_user: User,
    filename: str,
    content: bytes,
    parser_strategy: str,
    payment_source_id: Optional[uuid.UUID],
) -> StatementUploadResponse:
    try:
        raw_result = extract_raw_statement(filename, content)
    except StatementUploadError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    settings = get_settings()
    storage_path = save_secure_upload(
        settings.UPLOAD_DIR, str(current_user.id), filename, content
    )

    if raw_result.ocr_required:
        statement = Statement(
            user_id=current_user.id,
            payment_source_id=payment_source_id,
            original_filename=filename[:255],
            file_type=raw_result.file_type,
            storage_path=storage_path,
            row_count=0,
            status="ocr_required",
            error_message=raw_result.ocr_message,
            parser_strategy=parser_strategy,
        )
        db.add(statement)
        db.commit()
        db.refresh(statement)
        return StatementUploadResponse(
            statement_id=statement.id,
            original_filename=statement.original_filename,
            file_type=statement.file_type,
            parser_strategy=parser_strategy,
            status=statement.status,
            ocr_required=True,
            ocr_message=raw_result.ocr_message,
            row_count=0,
            valid_count=0,
            invalid_count=0,
            duplicate_count=0,
            preview_rows=[],
        )

    used_strategy, normalized = normalize_rows(
        raw_result.headers, raw_result.rows, requested_strategy=parser_strategy
    )
    flagged = flag_duplicates(db, current_user.id, normalized)
    validation_report = build_validation_report(
        flagged, used_strategy=used_strategy, file_type=raw_result.file_type
    )

    valid_count = sum(1 for r in flagged if r.is_valid)
    invalid_count = sum(1 for r in flagged if not r.is_valid)
    duplicate_count = sum(1 for r in flagged if r.is_duplicate)
    preview_dicts = [r.to_dict() for r in flagged]

    statement = Statement(
        user_id=current_user.id,
        payment_source_id=payment_source_id,
        original_filename=filename[:255],
        file_type=raw_result.file_type,
        storage_path=storage_path,
        row_count=len(flagged),
        duplicate_count=duplicate_count,
        invalid_count=invalid_count,
        parser_strategy=used_strategy,
        preview_json=preview_dicts,
        status="preview_ready",
    )
    db.add(statement)
    db.commit()
    db.refresh(statement)

    preview_items = [
        PreviewTransactionItem(**item, include=(item["is_valid"] and not item["is_duplicate"]))
        for item in preview_dicts
    ]

    return StatementUploadResponse(
        statement_id=statement.id,
        original_filename=statement.original_filename,
        file_type=statement.file_type,
        parser_strategy=used_strategy,
        status=statement.status,
        ocr_required=False,
        row_count=len(flagged),
        valid_count=valid_count,
        invalid_count=invalid_count,
        duplicate_count=duplicate_count,
        validation_report=validation_report,
        preview_rows=preview_items,
    )


@router.post(
    "/upload",
    response_model=StatementUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_statement(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
    parser_strategy: str = Form("auto"),
    payment_source_id: Optional[uuid.UUID] = Form(None),
) -> StatementUploadResponse:
    """Upload, validate, parse, and preview a PDF/CSV/XLSX/XLS statement."""
    enforce_rate_limit(
        "statement_upload",
        str(current_user.id),
        max_requests=20,
        window_seconds=60,
    )
    if payment_source_id is not None:
        ps = db.get(PaymentSource, payment_source_id)
        ensure_resource_owner(ps, current_user)

    content = await file.read()
    filename = file.filename or "statement"

    return await run_in_threadpool(
        _process_statement_upload,
        db=db,
        current_user=current_user,
        filename=filename,
        content=content,
        parser_strategy=parser_strategy,
        payment_source_id=payment_source_id,
    )


@router.post("/{statement_id}/confirm", response_model=StatementHistoryItem)
def confirm_statement_import(
    statement_id: uuid.UUID,
    payload: StatementConfirmRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> StatementHistoryItem:
    """Persist user-reviewed transactions for an owned statement in one DB transaction."""
    statement = db.get(Statement, statement_id)
    ensure_resource_owner(statement, current_user)
    assert statement is not None

    if statement.status == "ocr_required":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot confirm an OCR-required scanned PDF without extracted rows.",
        )

    ps_id = payload.payment_source_id or statement.payment_source_id
    if ps_id is not None:
        ps = db.get(PaymentSource, ps_id)
        ensure_resource_owner(ps, current_user)

    imported = 0
    skipped_invalid = 0
    skipped_dup = 0
    dates: List[datetime] = []

    candidate_refs = {item.reference_id for item in payload.rows if item.reference_id}
    existing_refs = (
        set(
            db.scalars(
                select(Transaction.reference_id).where(
                    Transaction.user_id == current_user.id,
                    Transaction.reference_id.in_(candidate_refs),
                )
            ).all()
        )
        if candidate_refs
        else set()
    )

    for item in payload.rows:
        if not item.include:
            if item.is_duplicate:
                skipped_dup += 1
            continue

        parsed_dt = parse_transaction_date(item.transaction_date)
        debit_val = parse_decimal_amount(item.debit)
        credit_val = parse_decimal_amount(item.credit)
        amt_val = parse_decimal_amount(item.amount)
        bal_val = parse_decimal_amount(item.balance)

        if debit_val is not None and debit_val > 0:
            txn_type = "debit"
            final_amt = debit_val
        elif credit_val is not None and credit_val > 0:
            txn_type = "credit"
            final_amt = credit_val
        elif amt_val is not None and amt_val > 0 and item.transaction_type in ("debit", "credit"):
            txn_type = item.transaction_type
            final_amt = amt_val
        else:
            skipped_invalid += 1
            continue

        if parsed_dt is None or not item.description.strip():
            skipped_invalid += 1
            continue

        dedup_hash = compute_dedup_hash(
            user_id=current_user.id,
            transaction_date_iso=parsed_dt.isoformat(),
            description=item.description,
            amount=str(final_amt),
            transaction_type=txn_type,
            balance=str(bal_val) if bal_val is not None else None,
        )

        # Safe duplicate guard before inserting
        if item.reference_id and item.reference_id in existing_refs and not item.is_duplicate:
            skipped_dup += 1
            continue
        if item.reference_id:
            existing_refs.add(item.reference_id)

        strategy_origin_map = {
            "phonepe_export": "phonepe_export",
            "gpay_export": "gpay_export",
        }
        source_origin = strategy_origin_map.get(
            statement.parser_strategy or "", "statement_upload"
        )

        txn = Transaction(
            user_id=current_user.id,
            statement_id=statement.id,
            payment_source_id=ps_id,
            transaction_date=parsed_dt,
            description=item.description.strip(),
            original_description=item.description.strip(),
            merchant_name=item.merchant_name.strip()[:150] if item.merchant_name else None,
            amount=Decimal(final_amt),
            balance=Decimal(bal_val) if bal_val is not None else None,
            transaction_type=txn_type,
            transaction_nature=item.transaction_nature or "standard",
            currency=current_user.default_currency,
            source_origin=source_origin,
            external_txn_id=item.reference_id,
            is_reconciled_duplicate=False,
            category=item.category.strip() or "Other",
            is_category_locked=False,
            reference_id=item.reference_id.strip()[:120] if item.reference_id else None,
            dedup_hash=dedup_hash,
        )
        db.add(txn)
        dates.append(parsed_dt)
        imported += 1

    statement.imported_count = imported
    statement.invalid_count = skipped_invalid
    statement.duplicate_count = skipped_dup
    statement.status = "processed"
    statement.processed_at = datetime.now(timezone.utc)
    if dates:
        statement.period_start = min(dates).date()
        statement.period_end = max(dates).date()

    db.commit()
    db.refresh(statement)
    return StatementHistoryItem.model_validate(statement)


@router.get("", response_model=List[StatementHistoryItem])
def list_statements(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> List[StatementHistoryItem]:
    """List statement import history for the authenticated user."""
    records = db.scalars(
        select(Statement)
        .where(Statement.user_id == current_user.id)
        .order_by(Statement.created_at.desc())
    ).all()
    return [StatementHistoryItem.model_validate(r) for r in records]
