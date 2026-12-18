"""Protected monthly budget management, alerts, and recommendations endpoints."""

from datetime import datetime, timezone
from typing import Annotated, Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ensure_resource_owner, get_current_user
from app.db.session import get_db
from app.models.budget import Budget
from app.models.user import User
from app.schemas.assistant_budget import (
    BudgetCreateRequest,
    BudgetItemResponse,
    BudgetsOverviewResponse,
    BudgetUpdateRequest,
    RecommendationsResponse,
)
from app.services.budget_service import (
    generate_budget_recommendations,
    get_budgets_with_utilization,
)

router = APIRouter(prefix="/budgets", tags=["Budgets"])


@router.get("", response_model=BudgetsOverviewResponse)
def list_budgets(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    month: Optional[str] = Query(
        default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"
    ),
) -> BudgetsOverviewResponse:
    """List user's budgets for month with live utilization and alerts."""
    res = get_budgets_with_utilization(db, current_user.id, month_str=month)
    return BudgetsOverviewResponse(**res)


@router.post("", response_model=BudgetItemResponse, status_code=status.HTTP_201_CREATED)
def create_or_update_budget(
    payload: BudgetCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> BudgetItemResponse:
    """Create a monthly budget (or reject duplicate for same category & month)."""
    existing = db.scalar(
        select(Budget).where(
            Budget.user_id == current_user.id,
            Budget.category == payload.category,
            Budget.month_year == payload.month_year,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A budget for {payload.category} in {payload.month_year} already exists.",
        )

    budget = Budget(
        user_id=current_user.id,
        category=payload.category,
        monthly_limit=payload.monthly_limit,
        alert_threshold_pct=payload.alert_threshold_pct,
        month_year=payload.month_year,
        currency=current_user.default_currency,
    )
    db.add(budget)
    db.commit()
    db.refresh(budget)

    state = get_budgets_with_utilization(db, current_user.id, month_str=payload.month_year)
    matched = next(b for b in state["budgets"] if b["id"] == budget.id)
    return BudgetItemResponse(**matched)


@router.patch("/{budget_id}", response_model=BudgetItemResponse)
def update_budget(
    budget_id: uuid.UUID,
    payload: BudgetUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> BudgetItemResponse:
    """Update a user-owned budget limit or alert threshold."""
    budget = db.get(Budget, budget_id)
    ensure_resource_owner(budget, current_user)
    assert budget is not None

    if payload.monthly_limit is not None:
        budget.monthly_limit = payload.monthly_limit
    if payload.alert_threshold_pct is not None:
        budget.alert_threshold_pct = payload.alert_threshold_pct
    budget.updated_at = datetime.now(timezone.utc)
    db.commit()

    state = get_budgets_with_utilization(db, current_user.id, month_str=budget.month_year)
    matched = next(b for b in state["budgets"] if b["id"] == budget.id)
    return BudgetItemResponse(**matched)


@router.delete("/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_budget(
    budget_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    """Delete a user-owned budget."""
    budget = db.get(Budget, budget_id)
    ensure_resource_owner(budget, current_user)
    db.delete(budget)
    db.commit()


@router.get("/recommendations", response_model=RecommendationsResponse)
def budget_recommendations(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    month: Optional[str] = Query(
        default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"
    ),
) -> RecommendationsResponse:
    """Return personalized budget and spending recommendations."""
    res = generate_budget_recommendations(db, current_user.id, month_str=month)
    return RecommendationsResponse(**res)
