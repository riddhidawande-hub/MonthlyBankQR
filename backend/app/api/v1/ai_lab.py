"""Protected Stage 14 AI Model Testing and Evaluation Lab endpoints."""

from __future__ import annotations

from statistics import mean, stdev
from typing import Annotated, Any, Dict, List, Literal, Optional

import numpy as np
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sklearn.ensemble import IsolationForest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.db.session import get_db
from app.ml.categorization_model import (
    MIN_DISTINCT_CLASSES,
    MIN_TRAINING_SAMPLES,
    ML_CONFIDENCE_THRESHOLD,
    get_model_status,
    predict_category_detailed,
)
from app.ml.spending_forecaster import (
    _evaluate_methods,
    _exponential_smoothing,
    _linear_regression_next,
    _moving_average,
    compute_spending_forecast,
)
from app.ml.synthetic_benchmark import run_synthetic_benchmark
from app.models.assistant_message import AssistantMessage
from app.models.spending_insight import SpendingInsight
from app.models.transaction import Transaction
from app.models.user import User

router = APIRouter(prefix="/ai-lab", tags=["AI Model Lab"])


class CategorizerTestRequest(BaseModel):
    description: str = Field(min_length=1, max_length=500)
    amount: Optional[float] = Field(default=None, ge=0)
    merchant_name: Optional[str] = Field(default=None, max_length=150)
    transaction_type: Literal["debit", "credit"] = "debit"
    transaction_nature: str = "standard"


class SyntheticAnomalyItem(BaseModel):
    description: str = Field(min_length=1, max_length=200)
    category: str = Field(default="Food & Dining", max_length=60)
    amount: float = Field(gt=0)
    day_of_month: int = Field(default=15, ge=1, le=31)
    weekday: int = Field(default=2, ge=0, le=6)


class AnomalyTestRequest(BaseModel):
    samples: List[SyntheticAnomalyItem] = Field(default_factory=list, max_length=50)


_DEFAULT_SYNTHETIC_ANOMALY_SAMPLES: List[Dict[str, Any]] = [
    {"description": "UPI/SWIGGY/Lunch Order", "category": "Food & Dining", "amount": 320.0, "day_of_month": 4, "weekday": 1},
    {"description": "UPI/ZOMATO/Dinner", "category": "Food & Dining", "amount": 480.0, "day_of_month": 7, "weekday": 4},
    {"description": "UPI/UBER/Office Commute", "category": "Transport", "amount": 260.0, "day_of_month": 10, "weekday": 0},
    {"description": "POS/BIGBASKET/Groceries", "category": "Food & Dining", "amount": 1450.0, "day_of_month": 12, "weekday": 2},
    {"description": "UPI/AIRTEL/Mobile Bill", "category": "Bills & Utilities", "amount": 799.0, "day_of_month": 15, "weekday": 5},
    {"description": "NETFLIX/Monthly Plan", "category": "Entertainment", "amount": 649.0, "day_of_month": 17, "weekday": 1},
    {"description": "POS/STARBUCKS/Coffee", "category": "Food & Dining", "amount": 410.0, "day_of_month": 19, "weekday": 3},
    {"description": "UPI/APOLLO/Pharmacy", "category": "Healthcare", "amount": 620.0, "day_of_month": 21, "weekday": 4},
    {"description": "POS/ELECTRONICS/Large Purchase", "category": "Shopping", "amount": 48500.0, "day_of_month": 24, "weekday": 6},
    {"description": "NEFT/UNUSUAL/High Value Outflow", "category": "Shopping", "amount": 72000.0, "day_of_month": 27, "weekday": 2},
]


def _build_improvement_report(benchmark: Dict[str, Any]) -> Dict[str, Any]:
    cls_report = benchmark.get("classification_report", {})
    cm_data = benchmark.get("confusion_matrix", {})
    labels: List[str] = cm_data.get("labels", [])
    matrix: List[List[int]] = cm_data.get("matrix", [])

    weak_categories: List[Dict[str, Any]] = []
    for cat in labels:
        stats = cls_report.get(cat)
        if not isinstance(stats, dict):
            continue
        f1 = round(float(stats.get("f1-score", 0.0)), 4)
        rec = round(float(stats.get("recall", 0.0)), 4)
        prec = round(float(stats.get("precision", 0.0)), 4)
        if f1 < 0.6 or rec < 0.6:
            weak_categories.append(
                {
                    "category": cat,
                    "precision": prec,
                    "recall": rec,
                    "f1_score": f1,
                    "support": int(stats.get("support", 0)),
                }
            )

    confusion_pairs: List[Dict[str, Any]] = []
    for i, true_label in enumerate(labels):
        if i >= len(matrix):
            continue
        for j, pred_label in enumerate(labels):
            if i != j and j < len(matrix[i]) and matrix[i][j] > 0:
                confusion_pairs.append(
                    {
                        "actual": true_label,
                        "predicted": pred_label,
                        "count": int(matrix[i][j]),
                    }
                )
    confusion_pairs.sort(key=lambda x: x["count"], reverse=True)

    recommendations = [
        {
            "area": "Vocabulary & Unseen Merchants",
            "recommendation": (
                "Add character n-grams (e.g., analyzer='char_wb', ngram_range=(3, 5)) alongside word n-grams "
                "or expand per-category training examples so unseen merchant names share subword patterns."
            ),
            "evidence": (
                f"{len(weak_categories)} categories scored below 0.60 F1/recall on held-out synthetic test samples."
            ),
        },
        {
            "area": "Human-in-the-Loop Manual Corrections",
            "recommendation": (
                "Encourage users to review and lock edge-case categories (is_category_locked=True) before retraining "
                "rather than auto-replacing the baseline model."
            ),
            "evidence": "Manual category locks are preserved during batch prediction and provide higher-signal labels.",
        },
        {
            "area": "Confidence Threshold & Rule-Based Fallback",
            "recommendation": (
                f"Keep ML_CONFIDENCE_THRESHOLD={ML_CONFIDENCE_THRESHOLD} active so low-confidence predictions "
                "safely fall back to deterministic rules instead of forcing uncertain ML labels."
            ),
            "evidence": f"Synthetic held-out accuracy={benchmark.get('accuracy')}, F1={benchmark.get('f1_weighted')}.",
        },
    ]

    return {
        "weak_categories": weak_categories,
        "top_confusions": confusion_pairs[:8],
        "recommendations": recommendations,
        "auto_replaced": False,
        "note": (
            "Recommendations are derived strictly from observed held-out evaluation results. "
            "No production model is auto-replaced without a new verified evaluation."
        ),
    }


@router.get("/overview")
def ai_lab_overview(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Dict[str, Any]:
    """Return status, versions, dataset sizes, metrics, and limitations for all 4 AI/ML models."""
    settings = get_settings()

    # 1. Categorization model
    cat_status = get_model_status(current_user.id)
    active_txn_count = int(
        db.scalar(
            select(func.count(Transaction.id)).where(
                Transaction.user_id == current_user.id,
                Transaction.is_deleted.is_(False),
            )
        )
        or 0
    )
    locked_txn_count = int(
        db.scalar(
            select(func.count(Transaction.id)).where(
                Transaction.user_id == current_user.id,
                Transaction.is_deleted.is_(False),
                Transaction.is_category_locked.is_(True),
            )
        )
        or 0
    )

    # 2. Anomaly detection
    active_expense_count = int(
        db.scalar(
            select(func.count(Transaction.id)).where(
                Transaction.user_id == current_user.id,
                Transaction.is_deleted.is_(False),
                Transaction.transaction_type == "debit",
                Transaction.transaction_nature != "transfer",
                Transaction.category != "Transfers",
            )
        )
        or 0
    )
    anomaly_count = int(
        db.scalar(
            select(func.count(SpendingInsight.id)).where(
                SpendingInsight.user_id == current_user.id,
                SpendingInsight.insight_type.in_(["anomaly_alert", "category_spike"]),
                SpendingInsight.is_dismissed.is_(False),
            )
        )
        or 0
    )
    latest_anomaly = db.scalar(
        select(SpendingInsight.created_at)
        .where(
            SpendingInsight.user_id == current_user.id,
            SpendingInsight.insight_type.in_(["anomaly_alert", "category_spike"]),
        )
        .order_by(SpendingInsight.created_at.desc())
        .limit(1)
    )
    if active_expense_count >= 8:
        anomaly_status = "Active (Isolation Forest + Statistical)"
    elif active_expense_count >= 4:
        anomaly_status = "Rule/Statistical Fallback (4-7 expenses)"
    else:
        anomaly_status = "Insufficient Data"

    # 3. Spending forecasting
    forecast = compute_spending_forecast(db, current_user.id, persist_metadata=False)

    # 4. AI financial assistant
    assistant_turns = int(
        db.scalar(
            select(func.count(AssistantMessage.id)).where(
                AssistantMessage.user_id == current_user.id
            )
        )
        or 0
    )
    external_llm_ready = bool(settings.LLM_API_KEY and settings.LLM_PROVIDER)

    models = [
        {
            "id": "categorization",
            "name": "Transaction Categorization Model",
            "algorithm": "TF-IDF (1-2 n-grams) + Logistic Regression (with Rule-Based Fallback)",
            "training_status": cat_status.get("status", "Not Trained"),
            "uses_fallback": cat_status.get("status") != "Trained",
            "version": f"v{cat_status.get('version', 0)}",
            "dataset_size": int(cat_status.get("sample_count", 0) or active_txn_count),
            "locked_records": locked_txn_count,
            "last_trained_at": cat_status.get("trained_at"),
            "metrics": cat_status.get("metrics"),
            "limitations": (
                f"Requires >= {MIN_TRAINING_SAMPLES} labeled transactions across >= {MIN_DISTINCT_CLASSES} categories. "
                f"Predictions below {ML_CONFIDENCE_THRESHOLD:.2f} confidence or untrained accounts fall back to deterministic rules."
            ),
        },
        {
            "id": "anomaly_detection",
            "name": "Anomaly Detection Model",
            "algorithm": "Scikit-learn Isolation Forest + IQR / Z-Score Statistical Baselines",
            "training_status": anomaly_status,
            "uses_fallback": active_expense_count < 8,
            "version": "iforest_v1",
            "dataset_size": active_expense_count,
            "last_trained_at": latest_anomaly.isoformat() if latest_anomaly else None,
            "metrics": {"active_alerts": anomaly_count},
            "limitations": (
                "Requires >= 4 active expenses for statistical baselines and >= 8 for Isolation Forest. "
                "Detects statistical outliers only — never labels transactions as confirmed fraud."
            ),
        },
        {
            "id": "forecasting",
            "name": "Spending Forecasting Models",
            "algorithm": "Moving Average (window=3), Exponential Smoothing (alpha=0.4), Linear Regression",
            "training_status": forecast.get("status", "Insufficient History"),
            "uses_fallback": not forecast.get("evaluation", {}).get("evaluated", False),
            "version": forecast.get("model_version", "forecast_v1"),
            "dataset_size": len(forecast.get("historical_months", [])),
            "last_trained_at": None,
            "metrics": forecast.get("evaluation"),
            "limitations": (
                "Walk-forward MAE, RMSE, and MAPE evaluation requires >= 4 completed historical months. "
                "Shorter histories fall back to daily run-rate or simple smoothing."
            ),
        },
        {
            "id": "assistant",
            "name": "AI Financial Assistant",
            "algorithm": (
                "Grounded Python Analytics Engine"
                + (f" + Optional {settings.LLM_PROVIDER.upper()} Rephrasing" if external_llm_ready else " (Local Only)")
            ),
            "training_status": "Active (Rule/Analytics Grounded)",
            "uses_fallback": not external_llm_ready,
            "version": "assistant_v1",
            "dataset_size": active_txn_count,
            "last_trained_at": None,
            "metrics": {"conversation_turns": assistant_turns},
            "limitations": (
                "All financial totals are computed deterministically in Python from authenticated PostgreSQL records. "
                "External LLM rephrasing requires explicit user consent and configured API credentials."
            ),
        },
    ]

    return {
        "models": models,
        "training_requirements": {
            "min_labeled_transactions": MIN_TRAINING_SAMPLES,
            "min_distinct_categories": MIN_DISTINCT_CLASSES,
            "confidence_threshold": ML_CONFIDENCE_THRESHOLD,
        },
    }


@router.post("/categorizer/test")
def test_categorizer(
    payload: CategorizerTestRequest,
    current_user: Annotated[User, Depends(get_current_user)],
) -> Dict[str, Any]:
    """Test transaction categorization and return real model confidence, alternatives, and fallback status."""
    result = predict_category_detailed(
        user_id=current_user.id,
        description=payload.description,
        merchant_name=payload.merchant_name,
        transaction_type=payload.transaction_type,
        transaction_nature=payload.transaction_nature,
    )
    result["amount"] = payload.amount
    return result


@router.get("/synthetic-benchmark")
def get_synthetic_benchmark(
    _current_user: Annotated[User, Depends(get_current_user)],
) -> Dict[str, Any]:
    """Run stratified synthetic benchmark in memory (never touches user DB) + improvement report."""
    benchmark = run_synthetic_benchmark()
    improvement_report = _build_improvement_report(benchmark)
    return {
        "benchmark": benchmark,
        "improvement_report": improvement_report,
    }


@router.post("/anomaly/test")
def test_anomaly_detector(
    payload: AnomalyTestRequest,
    _current_user: Annotated[User, Depends(get_current_user)],
) -> Dict[str, Any]:
    """Safely evaluate Isolation Forest + statistical outlier flags on synthetic spending examples in memory."""
    raw_samples = (
        [item.model_dump() for item in payload.samples]
        if payload.samples
        else list(_DEFAULT_SYNTHETIC_ANOMALY_SAMPLES)
    )
    if len(raw_samples) < 4:
        return {
            "is_synthetic": True,
            "status": "Insufficient Data",
            "fraud_disclaimer": "Anomaly flags indicate statistical outliers only, not confirmed fraud.",
            "results": [],
            "message": "Provide at least 4 synthetic expense samples to run anomaly detection.",
        }

    amounts = [float(s["amount"]) for s in raw_samples]
    g_mean = mean(amounts)
    g_std = stdev(amounts) if len(amounts) > 1 else 0.0
    q1, q3 = np.percentile(amounts, [25, 75])
    iqr = float(max(q3 - q1, 1.0))

    iforest_flags = [False] * len(raw_samples)
    iforest_scores: List[Optional[float]] = [None] * len(raw_samples)
    if len(raw_samples) >= 8:
        X = np.array(
            [
                [
                    float(s["amount"]),
                    float(s["day_of_month"]),
                    float(s["weekday"]),
                    (float(s["amount"]) - g_mean) / max(g_std, 1.0),
                    float(s["amount"]) / max(g_mean, 1.0),
                ]
                for s in raw_samples
            ],
            dtype=float,
        )
        model = IsolationForest(
            contamination=min(0.2, max(0.05, 1.5 / len(raw_samples))),
            random_state=42,
        )
        preds = model.fit_predict(X)
        scores = model.decision_function(X)
        iforest_flags = [int(p) == -1 for p in preds]
        iforest_scores = [round(float(-sc), 4) for sc in scores]

    results = []
    for idx, sample in enumerate(raw_samples):
        amt = float(sample["amount"])
        reasons: List[str] = []
        is_z = g_std > 0 and amt > g_mean + 2.0 * g_std
        is_iqr = amt > float(q3) + 1.5 * iqr
        stat_flag = is_z or is_iqr
        if is_z:
            reasons.append(f"Exceeds mean + 2.0 SD ({g_mean:.0f} avg)")
        if is_iqr:
            reasons.append(f"Exceeds Q3 + 1.5*IQR ({float(q3) + 1.5 * iqr:.0f})")
        if iforest_flags[idx]:
            reasons.append("Flagged by Isolation Forest")

        results.append(
            {
                "description": sample["description"],
                "category": sample["category"],
                "amount": amt,
                "iforest_score": iforest_scores[idx],
                "iforest_flagged": iforest_flags[idx],
                "statistical_flagged": stat_flag,
                "combined_flagged": stat_flag or iforest_flags[idx],
                "reasons": reasons,
            }
        )

    return {
        "is_synthetic": True,
        "status": "Evaluated" if len(raw_samples) >= 8 else "Statistical Fallback",
        "sample_count": len(raw_samples),
        "flagged_count": sum(1 for r in results if r["combined_flagged"]),
        "fraud_disclaimer": "Anomaly flags indicate statistical outliers only, not confirmed fraud.",
        "results": results,
    }


@router.get("/forecast/test")
def test_forecasters(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    mode: Literal["user", "synthetic"] = Query(default="synthetic"),
) -> Dict[str, Any]:
    """Compare Moving Average, Exponential Smoothing, and Linear Regression with MAE/RMSE/MAPE."""
    if mode == "user":
        forecast = compute_spending_forecast(db, current_user.id, persist_metadata=False)
        hist = forecast.get("historical_months", [])
        series = [float(m["expenses"]) for m in hist]
        labels = [str(m["month"]) for m in hist]
        evaluation = forecast.get("evaluation", {})
    else:
        # Synthetic 8-month non-PII series for isolated forecast method comparison
        labels = [
            "2026-01",
            "2026-02",
            "2026-03",
            "2026-04",
            "2026-05",
            "2026-06",
            "2026-07",
            "2026-08",
        ]
        series = [18400.0, 19200.0, 17900.0, 20500.0, 21100.0, 20800.0, 22400.0, 21950.0]
        evaluation = _evaluate_methods(series)

    comparison_series = []
    for idx, actual in enumerate(series):
        row: Dict[str, Any] = {"month": labels[idx], "actual": round(actual, 2)}
        if idx >= 3:
            hist_slice = series[:idx]
            row["moving_average"] = round(_moving_average(hist_slice), 2)
            row["exponential_smoothing"] = round(_exponential_smoothing(hist_slice), 2)
            row["linear_regression"] = round(_linear_regression_next(hist_slice), 2)
        else:
            row["moving_average"] = None
            row["exponential_smoothing"] = None
            row["linear_regression"] = None
        comparison_series.append(row)

    return {
        "is_synthetic": mode == "synthetic",
        "disclaimer": (
            "Synthetic 8-month series for model comparison only."
            if mode == "synthetic"
            else "Computed from authenticated user's active historical months."
        ),
        "months_count": len(series),
        "comparison_series": comparison_series,
        "evaluation": evaluation,
    }
