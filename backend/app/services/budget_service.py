"""Monthly budget utilization, approaching/exceeded alerts, and data-based recommendations."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.budget import Budget
from app.services.analytics import compute_overview_analytics


def get_budgets_with_utilization(
    db: Session,
    user_id: uuid.UUID,
    month_str: Optional[str] = None,
) -> Dict[str, Any]:
    """Return user's budgets for month_str with actual spend, remaining, and alert status."""
    now = datetime.now(timezone.utc)
    target_month = month_str or now.strftime("%Y-%m")

    analytics = compute_overview_analytics(db, user_id, month_str=target_month)
    total_expenses = float(analytics["summary"]["total_expenses"])
    cat_spend = {
        c["category"]: float(c["total"]) for c in analytics["category_breakdown"]
    }

    budgets = list(
        db.scalars(
            select(Budget)
            .where(Budget.user_id == user_id, Budget.month_year == target_month)
            .order_by(Budget.category.asc())
        ).all()
    )

    items: List[Dict[str, Any]] = []
    alerts: List[Dict[str, Any]] = []

    for b in budgets:
        limit_val = float(Decimal(b.monthly_limit))
        spent = total_expenses if b.category == "Overall" else cat_spend.get(b.category, 0.0)
        remaining = round(max(0.0, limit_val - spent), 2)
        over_by = round(max(0.0, spent - limit_val), 2)
        util_pct = round((spent / limit_val) * 100.0, 2) if limit_val > 0 else 0.0

        if util_pct >= 100.0:
            alert_status = "exceeded"
            alerts.append(
                {
                    "budget_id": str(b.id),
                    "category": b.category,
                    "status": "exceeded",
                    "utilization_pct": util_pct,
                    "message": (
                        f"{b.category} budget for {target_month} exceeded: "
                        f"₹{spent:,.2f} spent against ₹{limit_val:,.2f} limit (+₹{over_by:,.2f})."
                    ),
                }
            )
        elif util_pct >= float(b.alert_threshold_pct):
            alert_status = "approaching"
            alerts.append(
                {
                    "budget_id": str(b.id),
                    "category": b.category,
                    "status": "approaching",
                    "utilization_pct": util_pct,
                    "message": (
                        f"{b.category} budget for {target_month} is at {util_pct:.1f}% "
                        f"(₹{spent:,.2f} of ₹{limit_val:,.2f}; threshold {b.alert_threshold_pct}%)."
                    ),
                }
            )
        else:
            alert_status = "ok"

        items.append(
            {
                "id": b.id,
                "category": b.category,
                "monthly_limit": limit_val,
                "alert_threshold_pct": b.alert_threshold_pct,
                "month_year": b.month_year,
                "currency": b.currency,
                "actual_spent": round(spent, 2),
                "remaining": remaining,
                "over_by": over_by,
                "utilization_pct": util_pct,
                "status": alert_status,
            }
        )

    return {
        "month_year": target_month,
        "budgets": items,
        "alerts": alerts,
    }


def generate_budget_recommendations(
    db: Session,
    user_id: uuid.UUID,
    month_str: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate personalized recommendations grounded strictly in actual calculations."""
    now = datetime.now(timezone.utc)
    target_month = month_str or now.strftime("%Y-%m")

    analytics = compute_overview_analytics(db, user_id, month_str=target_month)
    budget_state = get_budgets_with_utilization(db, user_id, month_str=target_month)
    s = analytics["summary"]
    cmp = analytics["comparison"]

    recommendations: List[Dict[str, Any]] = []

    if s["transaction_count"] == 0:
        return {
            "month_year": target_month,
            "recommendations": [
                {
                    "title": "Add Transactions to Unlock Recommendations",
                    "detail": (
                        f"No active transactions exist for {target_month}. "
                        "Import a bank statement or add transactions to receive data-based recommendations."
                    ),
                    "priority": "info",
                }
            ],
        }

    # 1. Exceeded / approaching budget alerts
    for alert in budget_state["alerts"]:
        recommendations.append(
            {
                "title": f"Budget {alert['status'].title()}: {alert['category']}",
                "detail": alert["message"],
                "priority": "high" if alert["status"] == "exceeded" else "medium",
            }
        )

    # 2. Unbudgeted top spending category with estimated 10% savings opportunity
    budgeted_cats = {b["category"] for b in budget_state["budgets"]}
    if analytics["category_breakdown"]:
        top_cat = analytics["category_breakdown"][0]
        if top_cat["category"] not in budgeted_cats and top_cat["total"] > 0:
            suggested_lim = round(float(top_cat["total"]) * 0.90, 2)
            est_savings = round(float(top_cat["total"]) - suggested_lim, 2)
            recommendations.append(
                {
                    "id": f"rec-budget-{top_cat['category'].lower().replace(' ', '-')}",
                    "category": top_cat["category"],
                    "suggested_limit": suggested_lim,
                    "estimated_monthly_savings": est_savings,
                    "title": f"Consider Setting a {top_cat['category']} Budget",
                    "detail": (
                        f"{top_cat['category']} is your highest expense category in {target_month} "
                        f"at ₹{top_cat['total']:,.2f}. Setting a ₹{suggested_lim:,.2f} budget could save ~₹{est_savings:,.2f}/month."
                    ),
                    "priority": "medium",
                }
            )

    # 3. Significant MoM category increases
    for diff in cmp["category_differences"]:
        if diff["previous"] > 0 and diff["difference"] >= 500 and (diff["change_pct"] or 0) >= 25:
            suggested_lim = round(float(diff["previous"]) * 1.05, 2)
            est_savings = round(max(0.0, float(diff["current"]) - suggested_lim), 2)
            recommendations.append(
                {
                    "id": f"rec-mom-{diff['category'].lower().replace(' ', '-')}",
                    "category": diff["category"],
                    "suggested_limit": suggested_lim,
                    "estimated_monthly_savings": est_savings,
                    "title": f"Review {diff['category']} Increase",
                    "detail": (
                        f"{diff['category']} rose by ₹{diff['difference']:,.2f} "
                        f"(+{diff['change_pct']:.1f}%) compared to {analytics['previous_month']}. "
                        f"Capping near ₹{suggested_lim:,.2f} could save ~₹{est_savings:,.2f}/month."
                    ),
                    "priority": "medium",
                }
            )

    # 4. Zero / low savings rate note
    if s["total_income"] > 0 and s["savings_percentage"] is not None:
        if s["savings_percentage"] < 20.0:
            recommendations.append(
                {
                    "title": "Low Monthly Savings Rate",
                    "detail": (
                        f"Your savings rate in {target_month} is {s['savings_percentage']:.1f}% "
                        f"(₹{s['net_savings']:,.2f} saved out of ₹{s['total_income']:,.2f} income)."
                    ),
                    "priority": "high",
                }
            )

    if not recommendations:
        recommendations.append(
            {
                "title": "Spending Within Configured Parameters",
                "detail": (
                    f"In {target_month}, net expenses are ₹{s['total_expenses']:,.2f} "
                    f"against ₹{s['total_income']:,.2f} income with no budget overruns."
                ),
                "priority": "info",
            }
        )

    return {
        "month_year": target_month,
        "recommendations": recommendations,
    }
