"""Pydantic schemas for Stage 7 AI Assistant, Spending Forecasts, and Monthly Budgets."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.categorizer import TRANSACTION_CATEGORIES


class AssistantAskRequest(BaseModel):
    """Question payload for the AI Financial Assistant."""

    question: str = Field(min_length=2, max_length=500)
    month: Optional[str] = Field(
        default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"
    )
    allow_external_llm: bool = False


class AssistantAskResponse(BaseModel):
    """Grounded answer from the AI Financial Assistant."""

    message_id: uuid.UUID
    answer: str
    selected_month: str
    llm_used: bool
    supporting_data: Dict[str, Any]
    created_at: datetime


class AssistantHistoryItem(BaseModel):
    """Persisted conversation message."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    content: str
    selected_month: Optional[str]
    llm_used: bool
    supporting_data_json: Optional[Dict[str, Any]]
    created_at: datetime


class BudgetCreateRequest(BaseModel):
    """Create a monthly overall or category budget."""

    category: str = Field(min_length=1, max_length=80)
    monthly_limit: Decimal = Field(gt=Decimal("0.00"))
    alert_threshold_pct: int = Field(default=80, ge=10, le=100)
    month_year: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: str) -> str:
        if value != "Overall" and value not in TRANSACTION_CATEGORIES:
            raise ValueError(f"Unsupported budget category '{value}'.")
        return value


class BudgetUpdateRequest(BaseModel):
    """Update an existing budget's limit or alert threshold."""

    monthly_limit: Optional[Decimal] = Field(default=None, gt=Decimal("0.00"))
    alert_threshold_pct: Optional[int] = Field(default=None, ge=10, le=100)


class BudgetItemResponse(BaseModel):
    """Budget with real-time utilization and alert status."""

    id: uuid.UUID
    category: str
    monthly_limit: float
    alert_threshold_pct: int
    month_year: str
    currency: str
    actual_spent: float
    remaining: float
    over_by: float
    utilization_pct: float
    status: str


class BudgetAlertItem(BaseModel):
    """Approaching or exceeded budget alert."""

    budget_id: str
    category: str
    status: str
    utilization_pct: float
    message: str


class BudgetsOverviewResponse(BaseModel):
    """All budgets and active alerts for a month."""

    month_year: str
    budgets: List[BudgetItemResponse]
    alerts: List[BudgetAlertItem]


class RecommendationItem(BaseModel):
    """Data-backed recommendation."""

    id: Optional[str] = None
    category: Optional[str] = None
    suggested_limit: Optional[float] = None
    estimated_monthly_savings: Optional[float] = None
    title: str
    detail: str
    priority: str


class RecommendationsResponse(BaseModel):
    """Personalized budget and spending recommendations."""

    month_year: str
    recommendations: List[RecommendationItem]
