"""Protected Stage 5 financial analytics endpoints."""

from datetime import date
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.v1.transactions import _load_lookup_maps, _serialize_transaction
from app.db.session import get_db
from app.models.user import User
from app.schemas.analytics import OverviewAnalyticsResponse
from app.services.analytics import compute_overview_analytics

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/overview", response_model=OverviewAnalyticsResponse)
def get_overview_analytics(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    month: Optional[str] = Query(
        default=None,
        pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
        description="Target month in YYYY-MM format (defaults to current month)",
    ),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    category: Optional[str] = Query(default=None, max_length=80),
    source_origin: Optional[str] = Query(default=None, max_length=40),
) -> OverviewAnalyticsResponse:
    """Return monthly summary, MoM comparisons, daily & 6-month trends, and latest 10 txns."""
    data = compute_overview_analytics(
        db,
        current_user.id,
        month_str=month,
        date_from=date_from,
        date_to=date_to,
        category=category,
        source_origin=source_origin,
    )
    stmt_map, src_map = _load_lookup_maps(db, current_user.id)
    serialized_latest = [
        _serialize_transaction(txn, stmt_map, src_map)
        for txn in data["latest_transactions"]
    ]
    return OverviewAnalyticsResponse(
        selected_month=data["selected_month"],
        previous_month=data["previous_month"],
        is_incomplete_month=data["is_incomplete_month"],
        elapsed_days=data["elapsed_days"],
        summary=data["summary"],
        comparison=data["comparison"],
        elapsed_comparison=data["elapsed_comparison"],
        category_breakdown=data["category_breakdown"],
        merchant_breakdown=data["merchant_breakdown"],
        debit_vs_credit=data["debit_vs_credit"],
        six_month_series=data["six_month_series"],
        daily_series=data["daily_series"],
        latest_transactions=serialized_latest,
    )
