"""Pydantic schemas for statement upload, preview, confirmation, and history."""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class PreviewTransactionItem(BaseModel):
    """Editable extracted transaction row shown before final import."""

    row_index: int
    transaction_date: Optional[str] = None
    description: str = ""
    merchant_name: Optional[str] = None
    debit: Optional[str] = None
    credit: Optional[str] = None
    amount: Optional[str] = None
    transaction_type: Optional[str] = None
    transaction_nature: str = "standard"
    balance: Optional[str] = None
    reference_id: Optional[str] = None
    category: str = "Uncategorized"
    is_valid: bool = True
    validation_errors: List[str] = Field(default_factory=list)
    is_duplicate: bool = False
    duplicate_reason: Optional[str] = None
    dedup_hash: Optional[str] = None
    include: bool = True


class StatementUploadResponse(BaseModel):
    """Result of uploading and parsing a bank/UPI statement."""

    statement_id: uuid.UUID
    original_filename: str
    file_type: str
    parser_strategy: str
    status: str
    ocr_required: bool = False
    ocr_message: Optional[str] = None
    row_count: int
    valid_count: int
    invalid_count: int
    duplicate_count: int
    validation_report: Optional[Dict[str, Any]] = None
    preview_rows: List[PreviewTransactionItem]


class StatementConfirmRequest(BaseModel):
    """User-reviewed rows to persist into the transactions table."""

    rows: List[PreviewTransactionItem]
    payment_source_id: Optional[uuid.UUID] = None


class StatementHistoryItem(BaseModel):
    """Summary of an uploaded statement in import history."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    original_filename: str
    file_type: str
    parser_strategy: Optional[str]
    status: str
    row_count: int
    imported_count: int
    duplicate_count: int
    invalid_count: int
    error_message: Optional[str]
    created_at: datetime
    processed_at: Optional[datetime]
