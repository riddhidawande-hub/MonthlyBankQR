"""Pydantic schemas for transaction management, search, edit, soft-delete, and summary."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.services.categorizer import TRANSACTION_CATEGORIES


class ManualTransactionCreate(BaseModel):
    """Payload for manual transaction entry."""

    transaction_date: datetime
    description: str = Field(min_length=1, max_length=500)
    merchant_name: Optional[str] = Field(default=None, max_length=150)
    debit: Optional[Decimal] = Field(default=None, ge=Decimal("0.00"))
    credit: Optional[Decimal] = Field(default=None, ge=Decimal("0.00"))
    balance: Optional[Decimal] = None
    category: Optional[str] = Field(default=None, max_length=80)
    reference_id: Optional[str] = Field(default=None, max_length=120)
    payment_source_id: Optional[uuid.UUID] = None
    transaction_nature: Literal[
        "manual", "standard", "refund", "reversal", "transfer"
    ] = "manual"

    @model_validator(mode="after")
    def validate_debit_or_credit(self) -> "ManualTransactionCreate":
        """Ensure exactly one of debit or credit is strictly positive."""
        has_debit = self.debit is not None and self.debit > 0
        has_credit = self.credit is not None and self.credit > 0
        if has_debit and has_credit:
            raise ValueError("Provide either debit or credit, not both.")
        if not has_debit and not has_credit:
            raise ValueError("Either debit or credit must be greater than zero.")
        if self.category and self.category not in TRANSACTION_CATEGORIES:
            raise ValueError(f"Unsupported category '{self.category}'.")
        return self


class TransactionUpdateRequest(BaseModel):
    """Payload for editing an existing transaction."""

    transaction_date: Optional[datetime] = None
    description: Optional[str] = Field(default=None, min_length=1, max_length=500)
    merchant_name: Optional[str] = Field(default=None, max_length=150)
    debit: Optional[Decimal] = Field(default=None, ge=Decimal("0.00"))
    credit: Optional[Decimal] = Field(default=None, ge=Decimal("0.00"))
    amount: Optional[Decimal] = Field(default=None, gt=Decimal("0.00"))
    transaction_type: Optional[Literal["debit", "credit"]] = None
    transaction_nature: Optional[
        Literal["manual", "standard", "refund", "reversal", "transfer"]
    ] = None
    balance: Optional[Decimal] = None
    category: Optional[str] = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def validate_updates(self) -> "TransactionUpdateRequest":
        """Prevent invalid debit/credit combinations and unsupported categories."""
        has_debit = self.debit is not None and self.debit > 0
        has_credit = self.credit is not None and self.credit > 0
        if has_debit and has_credit:
            raise ValueError("Cannot set both debit and credit simultaneously.")
        if self.category is not None and self.category not in TRANSACTION_CATEGORIES:
            raise ValueError(f"Unsupported category '{self.category}'.")
        return self


class TransactionResponse(BaseModel):
    """Serialized transaction record with source and audit metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    statement_id: Optional[uuid.UUID]
    payment_source_id: Optional[uuid.UUID]
    payment_source_name: Optional[str] = None
    import_source: str = "Manual Entry"
    transaction_date: datetime
    description: str
    original_description: Optional[str] = None
    merchant_name: Optional[str]
    amount: Decimal
    balance: Optional[Decimal]
    transaction_type: str
    transaction_nature: str
    currency: str
    category: str
    is_category_locked: bool = False
    reference_id: Optional[str]
    is_deleted: bool = False
    deleted_at: Optional[datetime] = None
    last_modified_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class TransactionListResponse(BaseModel):
    """Paginated transaction history response."""

    items: List[TransactionResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class CategoryBreakdownItem(BaseModel):
    """Aggregated spend for a single category."""

    category: str
    total: Decimal


class TransactionSummaryResponse(BaseModel):
    """Financial summary excluding soft-deleted rows and handling refunds/transfers."""

    total_income: Decimal
    total_expenses: Decimal
    net_savings: Decimal
    refunds_total: Decimal
    transfers_total: Decimal
    active_count: int
    deleted_count: int
    category_breakdown: List[CategoryBreakdownItem]
    monthly_series: List[Dict[str, object]]
