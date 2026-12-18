"""Spending forecasting engine using Moving Average, Exponential Smoothing, and Linear Regression."""

from calendar import monthrange
from collections import defaultdict
from datetime import datetime, timezone
import math
from typing import Any, Dict, List, Optional
import uuid

import numpy as np
from sklearn.linear_model import LinearRegression
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.budget import Budget
from app.models.spending_insight import SpendingInsight
from app.models.transaction import Transaction
from app.services.analytics import _aggregate_transactions

FORECAST_MODEL_VERSION = "forecast_v1"


def _moving_average(values: List[float], window: int = 3) -> float:
    tail = values[-window:]
    return sum(tail) / len(tail)


def _exponential_smoothing(values: List[float], alpha: float = 0.4) -> float:
    level = values[0]
    for v in values[1:]:
        level = alpha * v + (1 - alpha) * level
    return level


def _linear_regression_next(values: List[float]) -> float:
    X = np.arange(len(values), dtype=float).reshape(-1, 1)
    y = np.array(values, dtype=float)
    model = LinearRegression()
    model.fit(X, y)
    pred = float(model.predict(np.array([[float(len(values))]]))[0])
    return max(0.0, pred)


def _evaluate_methods(series: List[float]) -> Dict[str, Any]:
    """Walk-forward backtest on historical months (requires >= 4 months)."""
    if len(series) < 4:
        return {
            "evaluated": False,
            "best_method": "exponential_smoothing" if len(series) >= 2 else "insufficient_history",
            "methods": {},
            "message": "Need at least 4 historical months for walk-forward forecast evaluation.",
        }

    errors: Dict[str, List[float]] = {
        "moving_average": [],
        "exponential_smoothing": [],
        "linear_regression": [],
    }
    actuals: List[float] = []

    for i in range(3, len(series)):
        hist = series[:i]
        actual = series[i]
        actuals.append(actual)
        errors["moving_average"].append(actual - _moving_average(hist))
        errors["exponential_smoothing"].append(actual - _exponential_smoothing(hist))
        errors["linear_regression"].append(actual - _linear_regression_next(hist))

    metrics: Dict[str, Dict[str, Optional[float]]] = {}
    for name, errs in errors.items():
        mae = sum(abs(e) for e in errs) / len(errs)
        rmse = math.sqrt(sum(e * e for e in errs) / len(errs))
        pct_errs = [
            abs(e) / a * 100.0 for e, a in zip(errs, actuals) if a > 0
        ]
        mape = round(sum(pct_errs) / len(pct_errs), 2) if pct_errs else None
        metrics[name] = {
            "mae": round(mae, 2),
            "rmse": round(rmse, 2),
            "mape_pct": mape,
        }

    best_method = min(metrics.keys(), key=lambda m: metrics[m]["mae"] or 0.0)
    return {
        "evaluated": True,
        "best_method": best_method,
        "methods": metrics,
        "backtest_months": len(actuals),
        "message": f"Walk-forward evaluation completed across {len(actuals)} months.",
    }


def compute_spending_forecast(
    db: Session,
    user_id: uuid.UUID,
    month_str: Optional[str] = None,
    persist_metadata: bool = True,
) -> Dict[str, Any]:
    """Forecast month-end & category expenses, savings, and budget overruns."""
    now = datetime.now(timezone.utc)
    if month_str:
        year, month = map(int, month_str.split("-"))
    else:
        year, month = now.year, now.month
    target_month = f"{year:04d}-{month:02d}"

    active_txns = list(
        db.scalars(
            select(Transaction)
            .where(
                Transaction.user_id == user_id,
                Transaction.is_deleted.is_(False),
                Transaction.is_reconciled_duplicate.is_(False),
            )
            .order_by(Transaction.transaction_date.asc())
        ).all()
    )

    by_month: Dict[str, List[Transaction]] = defaultdict(list)
    for t in active_txns:
        by_month[t.transaction_date.strftime("%Y-%m")].append(t)

    sorted_months = sorted(by_month.keys())
    completed_months = [m for m in sorted_months if m < target_month]
    curr_txns = by_month.get(target_month, [])
    curr_agg = _aggregate_transactions(curr_txns)

    actual_income = float(curr_agg["total_income"])
    actual_expenses = float(curr_agg["total_expenses"])
    actual_savings = float(curr_agg["net_savings"])

    is_incomplete = year == now.year and month == now.month
    days_in_month = monthrange(year, month)[1]
    elapsed_days = max(1, min(now.day, days_in_month)) if is_incomplete else days_in_month

    hist_expenses = [
        float(_aggregate_transactions(by_month[m])["total_expenses"])
        for m in completed_months
    ]
    hist_incomes = [
        float(_aggregate_transactions(by_month[m])["total_income"])
        for m in completed_months
    ]

    evaluation = _evaluate_methods(hist_expenses)

    if len(hist_expenses) < 3 and actual_expenses == 0.0:
        return {
            "status": "Insufficient History",
            "model_version": FORECAST_MODEL_VERSION,
            "selected_month": target_month,
            "is_incomplete_month": is_incomplete,
            "elapsed_days": elapsed_days,
            "days_in_month": days_in_month,
            "actual_income": actual_income,
            "actual_expenses": actual_expenses,
            "actual_savings": actual_savings,
            "predicted_month_end_expenses": None,
            "predicted_next_month_expenses": None,
            "next_month_confidence_interval": None,
            "predicted_savings": None,
            "method_used": None,
            "evaluation": evaluation,
            "category_forecasts": [],
            "budget_overruns": [],
            "message": (
                f"Need at least 3 completed historical months for time-series forecasting "
                f"(found {len(hist_expenses)})."
            ),
        }

    # Compute forecasts using available methods
    if len(hist_expenses) >= 3:
        ma_pred = _moving_average(hist_expenses)
        es_pred = _exponential_smoothing(hist_expenses)
        lr_pred = _linear_regression_next(hist_expenses)
        best = evaluation["best_method"]
        model_pred = {
            "moving_average": ma_pred,
            "exponential_smoothing": es_pred,
            "linear_regression": lr_pred,
        }.get(best, es_pred)
        method_used = best
    else:
        # Daily run-rate fallback for incomplete month with active spend
        model_pred = (actual_expenses / elapsed_days) * days_in_month
        method_used = "daily_run_rate"

    if is_incomplete and actual_expenses > 0:
        run_rate_pred = (actual_expenses / elapsed_days) * days_in_month
        month_end_pred = round(max(actual_expenses, (model_pred + run_rate_pred) / 2.0), 2)
    else:
        month_end_pred = round(max(actual_expenses, model_pred), 2)

    next_month_series = hist_expenses + ([month_end_pred] if month_end_pred > 0 else [])
    next_month_pred = (
        round(_exponential_smoothing(next_month_series), 2)
        if next_month_series
        else None
    )
    next_month_ci = None
    if len(hist_expenses) >= 3 and next_month_pred is not None:
        std_val = float(np.std(np.array(hist_expenses, dtype=float), ddof=1))
        margin = 1.96 * std_val
        next_month_ci = {
            "lower": round(max(0.0, next_month_pred - margin), 2),
            "upper": round(next_month_pred + margin, 2),
            "confidence_level": 0.95,
        }

    expected_income = (
        round(max(actual_income, _moving_average(hist_incomes)), 2)
        if hist_incomes and is_incomplete
        else actual_income
    )
    predicted_savings = round(expected_income - month_end_pred, 2)

    # Category-level forecasts
    curr_cat_actual = {
        c["category"]: float(c["total"]) for c in curr_agg["category_breakdown"]
    }
    all_cats = set(curr_cat_actual.keys())
    hist_cat_series: Dict[str, List[float]] = defaultdict(list)
    for m in completed_months:
        m_agg = _aggregate_transactions(by_month[m])
        m_map = {c["category"]: float(c["total"]) for c in m_agg["category_breakdown"]}
        all_cats.update(m_map.keys())
    for cat in all_cats:
        for m in completed_months:
            m_agg = _aggregate_transactions(by_month[m])
            m_map = {c["category"]: float(c["total"]) for c in m_agg["category_breakdown"]}
            hist_cat_series[cat].append(m_map.get(cat, 0.0))

    category_forecasts = []
    for cat in sorted(all_cats):
        actual_c = curr_cat_actual.get(cat, 0.0)
        series_c = hist_cat_series.get(cat, [])
        if len(series_c) >= 2:
            pred_c = _exponential_smoothing(series_c)
        elif is_incomplete and actual_c > 0:
            pred_c = (actual_c / elapsed_days) * days_in_month
        else:
            pred_c = actual_c
        pred_c = round(max(actual_c, pred_c), 2)
        category_forecasts.append(
            {
                "category": cat,
                "actual": round(actual_c, 2),
                "predicted": pred_c,
            }
        )

    # Budget overrun projections
    budgets = list(
        db.scalars(
            select(Budget).where(
                Budget.user_id == user_id,
                Budget.month_year == target_month,
            )
        ).all()
    )
    cat_pred_map = {c["category"]: c["predicted"] for c in category_forecasts}
    budget_overruns = []
    for b in budgets:
        limit_val = float(b.monthly_limit)
        proj = (
            month_end_pred
            if b.category == "Overall"
            else cat_pred_map.get(b.category, 0.0)
        )
        if proj > limit_val:
            budget_overruns.append(
                {
                    "category": b.category,
                    "monthly_limit": limit_val,
                    "projected_spend": proj,
                    "projected_overrun": round(proj - limit_val, 2),
                }
            )

    if persist_metadata:
        existing_meta = db.scalar(
            select(SpendingInsight).where(
                SpendingInsight.user_id == user_id,
                SpendingInsight.insight_type == "forecast_run",
                SpendingInsight.period_month == target_month,
            )
        )
        meta_payload = {
            "model_version": FORECAST_MODEL_VERSION,
            "method_used": method_used,
            "predicted_month_end_expenses": month_end_pred,
            "evaluation": evaluation,
        }
        if existing_meta is None:
            db.add(
                SpendingInsight(
                    user_id=user_id,
                    insight_type="forecast_run",
                    title=f"Spending Forecast ({target_month})",
                    summary=f"Month-end expenditure forecast using {method_used}: ₹{month_end_pred:,.2f}.",
                    severity="info",
                    period_month=target_month,
                    metrics_json=meta_payload,
                )
            )
        else:
            existing_meta.summary = f"Month-end expenditure forecast using {method_used}: ₹{month_end_pred:,.2f}."
            existing_meta.metrics_json = meta_payload
        db.commit()

    return {
        "status": "Ready",
        "model_version": FORECAST_MODEL_VERSION,
        "selected_month": target_month,
        "next_month_confidence_interval": next_month_ci,
        "is_incomplete_month": is_incomplete,
        "elapsed_days": elapsed_days,
        "days_in_month": days_in_month,
        "actual_income": actual_income,
        "actual_expenses": actual_expenses,
        "actual_savings": actual_savings,
        "predicted_month_end_expenses": month_end_pred,
        "predicted_next_month_expenses": next_month_pred,
        "predicted_savings": predicted_savings,
        "method_used": method_used,
        "evaluation": evaluation,
        "category_forecasts": sorted(
            category_forecasts, key=lambda x: x["predicted"], reverse=True
        ),
        "budget_overruns": budget_overruns,
        "message": f"Forecast computed using {method_used}.",
    }
