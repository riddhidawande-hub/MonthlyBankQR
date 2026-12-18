"""Protected Stage 6 ML categorization, anomaly detection, and observations endpoints."""

from datetime import datetime, timezone
from typing import Annotated, List, Optional
import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ensure_resource_owner, get_current_user
from app.db.session import get_db
from app.ml.anomaly_detector import run_anomaly_detection
from app.ml.categorization_model import (
    apply_predictions_to_user_transactions,
    get_model_status,
    predict_category,
    train_user_categorizer,
)
from app.models.spending_insight import SpendingInsight
from app.models.user import User
from app.schemas.insights import (
    AnomalyAlertItem,
    AnomalyDetectResponse,
    ApplyPredictionsResponse,
    ModelStatusResponse,
    ObservationsResponse,
    PredictCategoryRequest,
    PredictCategoryResponse,
)
from app.services.insights_service import (
    detect_recurring_transactions,
    generate_personalized_observations,
)

router = APIRouter(prefix="/insights", tags=["ML & Spending Insights"])


@router.get("/model-status", response_model=ModelStatusResponse)
def model_status(
    current_user: Annotated[User, Depends(get_current_user)],
) -> ModelStatusResponse:
    """Return current user's categorization model status and metrics."""
    return ModelStatusResponse(**get_model_status(current_user.id))


@router.get("/evaluation", response_model=ModelStatusResponse)
def model_evaluation(
    current_user: Annotated[User, Depends(get_current_user)],
) -> ModelStatusResponse:
    """Return latest model evaluation metrics (accuracy, precision, recall, F1, confusion matrix)."""
    return ModelStatusResponse(**get_model_status(current_user.id))


@router.post("/train", response_model=ModelStatusResponse)
def train_model(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ModelStatusResponse:
    """Train and evaluate TF-IDF + Logistic Regression on user's labeled history."""
    result = train_user_categorizer(db, current_user.id)
    return ModelStatusResponse(**result)


@router.post("/predict", response_model=PredictCategoryResponse)
def predict_transaction_category(
    payload: PredictCategoryRequest,
    current_user: Annotated[User, Depends(get_current_user)],
) -> PredictCategoryResponse:
    """Predict category and confidence for a transaction description."""
    cat, conf, source = predict_category(
        user_id=current_user.id,
        description=payload.description,
        merchant_name=payload.merchant_name,
        transaction_type=payload.transaction_type,
        transaction_nature=payload.transaction_nature,
    )
    return PredictCategoryResponse(
        predicted_category=cat, confidence=conf, source=source
    )


@router.post("/predict/apply", response_model=ApplyPredictionsResponse)
def apply_predictions(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApplyPredictionsResponse:
    """Apply ML predictions to unlocked user transactions, preserving manual overrides."""
    res = apply_predictions_to_user_transactions(db, current_user.id)
    return ApplyPredictionsResponse(**res)


@router.post("/anomalies/detect", response_model=AnomalyDetectResponse)
def detect_anomalies(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    month: Optional[str] = Query(
        default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"
    ),
) -> AnomalyDetectResponse:
    """Run Isolation Forest and statistical anomaly detection for the user."""
    res = run_anomaly_detection(db, current_user.id, month_str=month)
    return AnomalyDetectResponse(**res)


@router.get("/anomalies", response_model=List[AnomalyAlertItem])
def list_anomalies(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    include_dismissed: bool = Query(default=False),
) -> List[AnomalyAlertItem]:
    """List anomaly alerts and category spikes for the authenticated user."""
    conditions = [
        SpendingInsight.user_id == current_user.id,
        SpendingInsight.insight_type.in_(["anomaly_alert", "category_spike"]),
    ]
    if not include_dismissed:
        conditions.append(SpendingInsight.is_dismissed.is_(False))

    rows = db.scalars(
        select(SpendingInsight)
        .where(*conditions)
        .order_by(SpendingInsight.created_at.desc())
    ).all()
    return [AnomalyAlertItem.model_validate(r) for r in rows]


@router.post("/anomalies/{insight_id}/dismiss", response_model=AnomalyAlertItem)
def dismiss_anomaly(
    insight_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AnomalyAlertItem:
    """Dismiss an anomaly alert after verifying user ownership."""
    alert = db.get(SpendingInsight, insight_id)
    ensure_resource_owner(alert, current_user)
    assert alert is not None

    alert.is_dismissed = True
    alert.dismissed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(alert)
    return AnomalyAlertItem.model_validate(alert)


@router.get("/observations", response_model=ObservationsResponse)
def get_observations(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    month: Optional[str] = Query(
        default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"
    ),
) -> ObservationsResponse:
    """Return personalized observations derived strictly from actual calculated data."""
    res = generate_personalized_observations(db, current_user.id, month_str=month)
    return ObservationsResponse(**res)


@router.get("/recurring")
def get_recurring_expenses(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    """Detect recurring multi-month expenses for the authenticated user."""
    return detect_recurring_transactions(db, current_user.id)
