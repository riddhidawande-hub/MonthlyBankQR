"""Pydantic schemas for Stage 6 ML categorization, anomaly detection, and observations."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field


class PredictCategoryRequest(BaseModel):
    """Request to predict a transaction category."""

    description: str = Field(min_length=1, max_length=500)
    merchant_name: Optional[str] = Field(default=None, max_length=150)
    transaction_type: Literal["debit", "credit"] = "debit"
    transaction_nature: str = "standard"


class PredictCategoryResponse(BaseModel):
    """Predicted category, confidence, and source (ML or rule-based fallback)."""

    predicted_category: str
    confidence: float
    source: str


class ApplyPredictionsResponse(BaseModel):
    """Result of applying ML/fallback predictions across unlocked user transactions."""

    total_evaluated: int
    updated_categories: int
    preserved_locked: int


class ModelStatusResponse(BaseModel):
    """Categorization model status, version, and evaluation metrics."""

    status: str
    version: int
    trained_at: Optional[str] = None
    sample_count: int
    classes: List[str] = Field(default_factory=list)
    metrics: Optional[Dict[str, Any]] = None
    message: str


class AnomalyDetectResponse(BaseModel):
    """Summary of an anomaly detection run."""

    status: str
    analyzed_count: int
    anomalies_detected: int
    message: str


class AnomalyAlertItem(BaseModel):
    """Stored anomaly or category spike alert."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    insight_type: str
    title: str
    summary: str
    severity: str
    period_month: Optional[str]
    transaction_id: Optional[uuid.UUID]
    is_dismissed: bool
    dismissed_at: Optional[datetime]
    metrics_json: Optional[Dict[str, Any]]
    created_at: datetime


class ObservationItem(BaseModel):
    """Data-backed personalized spending observation."""

    title: str
    detail: str
    category: str
    supporting_values: Dict[str, Any]


class ObservationsResponse(BaseModel):
    """Observations response for a target month."""

    selected_month: str
    previous_month: str
    observations: List[ObservationItem]
