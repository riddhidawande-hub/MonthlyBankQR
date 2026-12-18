"""Pydantic schemas for Stage 5 overview and spending analytics."""

from typing import List, Optional

from pydantic import BaseModel

from app.schemas.transaction import TransactionResponse


class OverviewSummaryMetrics(BaseModel):
    """Selected-month financial summary."""

    total_income: float
    total_expenses: float
    net_savings: float
    savings_percentage: Optional[float]
    refunds_total: float
    transfers_total: float
    transaction_count: int
    closing_balance: Optional[float]
    highest_expense_category: Optional[str]


class CategoryDiffItem(BaseModel):
    """Category-level month-over-month comparison."""

    category: str
    current: float
    previous: float
    difference: float
    change_pct: Optional[float]


class MonthComparisonMetrics(BaseModel):
    """Full-month comparison against previous calendar month."""

    previous_income: float
    previous_expenses: float
    previous_savings: float
    income_change_pct: Optional[float]
    expense_change_pct: Optional[float]
    savings_change_pct: Optional[float]
    category_differences: List[CategoryDiffItem]


class ElapsedComparisonMetrics(BaseModel):
    """Equivalent elapsed-days comparison for incomplete months."""

    elapsed_days: int
    current_income: float
    previous_income: float
    current_expenses: float
    previous_expenses: float
    current_savings: float
    previous_savings: float
    income_change_pct: Optional[float]
    expense_change_pct: Optional[float]


class CategoryTotalItem(BaseModel):
    """Category spend entry."""

    category: str
    total: float


class MerchantTotalItem(BaseModel):
    """Merchant spend entry."""

    merchant: str
    total: float


class DebitVsCreditMetrics(BaseModel):
    """Debit vs credit volume and count."""

    debit_total: float
    credit_total: float
    debit_count: int
    credit_count: int


class MonthlySeriesPoint(BaseModel):
    """Single month point for 6-month income, expense, and savings charts."""

    month: str
    income: float
    expense: float
    savings: float


class DailySeriesPoint(BaseModel):
    """Single day point for daily income and expenditure charts."""

    date: str
    income: float
    expense: float


class OverviewAnalyticsResponse(BaseModel):
    """Complete Stage 5/18 Overview dashboard analytics payload."""

    selected_month: str
    previous_month: str
    is_incomplete_month: bool
    elapsed_days: int
    summary: OverviewSummaryMetrics
    comparison: MonthComparisonMetrics
    elapsed_comparison: ElapsedComparisonMetrics
    category_breakdown: List[CategoryTotalItem]
    merchant_breakdown: List[MerchantTotalItem]
    debit_vs_credit: DebitVsCreditMetrics
    six_month_series: List[MonthlySeriesPoint]
    daily_series: List[DailySeriesPoint] = []
    latest_transactions: List[TransactionResponse]
