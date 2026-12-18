"""Protected Stage 18 Savings Goals CRUD endpoints."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, List, Optional
import uuid

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ensure_resource_owner, get_current_user
from app.db.session import get_db
from app.models.savings_goal import SavingsGoal
from app.models.user import User

router = APIRouter(prefix="/goals", tags=["Savings Goals"])


class SavingsGoalCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    target_amount: Decimal = Field(gt=Decimal("0.00"))
    saved_amount: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    target_date: Optional[date] = None
    notes: Optional[str] = Field(default=None, max_length=255)


class SavingsGoalUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=120)
    target_amount: Optional[Decimal] = Field(default=None, gt=Decimal("0.00"))
    saved_amount: Optional[Decimal] = Field(default=None, ge=Decimal("0.00"))
    target_date: Optional[date] = None
    notes: Optional[str] = Field(default=None, max_length=255)


class SavingsGoalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    target_amount: Decimal
    saved_amount: Decimal
    progress_pct: float
    target_date: Optional[date]
    notes: Optional[str]
    created_at: datetime
    updated_at: datetime


def _serialize_goal(goal: SavingsGoal) -> SavingsGoalResponse:
    target = float(goal.target_amount)
    saved = float(goal.saved_amount)
    pct = round(min(100.0, (saved / target) * 100.0), 1) if target > 0 else 0.0
    return SavingsGoalResponse(
        id=goal.id,
        title=goal.title,
        target_amount=goal.target_amount,
        saved_amount=goal.saved_amount,
        progress_pct=pct,
        target_date=goal.target_date,
        notes=goal.notes,
        created_at=goal.created_at,
        updated_at=goal.updated_at,
    )


@router.get("", response_model=List[SavingsGoalResponse])
def list_savings_goals(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> List[SavingsGoalResponse]:
    """List all savings goals owned by current_user."""
    rows = list(
        db.scalars(
            select(SavingsGoal)
            .where(SavingsGoal.user_id == current_user.id)
            .order_by(SavingsGoal.created_at.desc())
        ).all()
    )
    return [_serialize_goal(g) for g in rows]


@router.post("", response_model=SavingsGoalResponse, status_code=status.HTTP_201_CREATED)
def create_savings_goal(
    payload: SavingsGoalCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SavingsGoalResponse:
    """Create a new savings goal for current_user."""
    goal = SavingsGoal(
        user_id=current_user.id,
        title=payload.title.strip(),
        target_amount=payload.target_amount,
        saved_amount=payload.saved_amount,
        target_date=payload.target_date,
        notes=payload.notes.strip() if payload.notes else None,
    )
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return _serialize_goal(goal)


@router.patch("/{goal_id}", response_model=SavingsGoalResponse)
def update_savings_goal(
    goal_id: uuid.UUID,
    payload: SavingsGoalUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SavingsGoalResponse:
    """Update a user-owned savings goal."""
    goal = db.get(SavingsGoal, goal_id)
    ensure_resource_owner(goal, current_user)
    assert goal is not None

    if payload.title is not None:
        goal.title = payload.title.strip()
    if payload.target_amount is not None:
        goal.target_amount = payload.target_amount
    if payload.saved_amount is not None:
        goal.saved_amount = payload.saved_amount
    if payload.target_date is not None:
        goal.target_date = payload.target_date
    if payload.notes is not None:
        goal.notes = payload.notes.strip() or None

    db.commit()
    db.refresh(goal)
    return _serialize_goal(goal)


@router.delete("/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_savings_goal(
    goal_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """Delete a user-owned savings goal."""
    goal = db.get(SavingsGoal, goal_id)
    ensure_resource_owner(goal, current_user)
    assert goal is not None

    db.delete(goal)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
