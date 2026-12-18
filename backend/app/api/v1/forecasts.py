"""Protected Stage 7 spending forecast and evaluation endpoints."""

from typing import Annotated, Any, Dict, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.ml.spending_forecaster import compute_spending_forecast
from app.models.user import User

router = APIRouter(prefix="/forecasts", tags=["Spending Forecasts"])


@router.get("/spending")
def get_spending_forecast(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    month: Optional[str] = Query(
        default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"
    ),
) -> Dict[str, Any]:
    """Return month-end, next-month, category, and budget overrun forecasts."""
    return compute_spending_forecast(db, current_user.id, month_str=month)


@router.get("/evaluation")
def get_forecast_evaluation(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    month: Optional[str] = Query(
        default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"
    ),
) -> Dict[str, Any]:
    """Return walk-forward MAE/RMSE/MAPE evaluation metrics for forecasting models."""
    res = compute_spending_forecast(
        db, current_user.id, month_str=month, persist_metadata=False
    )
    return {
        "model_version": res["model_version"],
        "selected_month": res["selected_month"],
        "status": res["status"],
        "evaluation": res["evaluation"],
    }
