"""Pydantic schemas for monthly PDF reports (never exposing internal file paths)."""

from datetime import datetime
from decimal import Decimal
from typing import Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field


class ReportGenerateRequest(BaseModel):
    """Request to generate a monthly PDF financial report."""

    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")


class ReportResponse(BaseModel):
    """Public report metadata (omits internal server storage paths)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    report_month: str
    version: int
    title: str
    total_income: Decimal
    total_expense: Decimal
    net_savings: Decimal
    savings_percentage: Optional[float]
    transaction_count: int
    is_incomplete_month: bool
    status: str
    summary_text: Optional[str]
    error_message: Optional[str]
    generated_at: Optional[datetime]
    created_at: datetime


class ReportStatusResponse(BaseModel):
    """Report generation status response."""

    id: uuid.UUID
    report_month: str
    version: int
    status: str
    generated_at: Optional[datetime]
    error_message: Optional[str]
