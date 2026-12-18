"""Data-backed personalized spending observations using actual calculated metrics only."""

from collections import defaultdict
from statistics import mean
from typing import Any, Dict, List, Optional
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.transaction import Transaction
from app.services.analytics import compute_overview_analytics


def generate_personalized_observations(
    db: Session,
    user_id: uuid.UUID,
    month_str: Optional[str] = None,
) -> Dict[str, Any]:
    """Generate factual observations strictly from computed financial metrics."""
    analytics = compute_overview_analytics(db, user_id, month_str=month_str)
    s = analytics["summary"]
    cmp = analytics["comparison"]
    sel_month = analytics["selected_month"]
    prev_month = analytics["previous_month"]

    observations: List[Dict[str, Any]] = []

    if s["transaction_count"] == 0:
        observations.append(
            {
                "title": f"No Active Transactions in {sel_month}",
                "detail": (
                    f"No active transactions were recorded for {sel_month}. "
                    "Upload a bank or UPI statement or add a manual transaction to generate insights."
                ),
                "category": "general",
                "supporting_values": {"transaction_count": 0, "period": sel_month},
            }
        )
        return {
            "selected_month": sel_month,
            "previous_month": prev_month,
            "observations": observations,
        }

    # 1. Savings rate observation
    if s["total_income"] > 0 and s["savings_percentage"] is not None:
        observations.append(
            {
                "title": "Monthly Savings Performance",
                "detail": (
                    f"In {sel_month}, net savings reached ₹{s['net_savings']:,.2f} "
                    f"({s['savings_percentage']:.1f}% of ₹{s['total_income']:,.2f} income)."
                ),
                "category": "savings",
                "supporting_values": {
                    "income": s["total_income"],
                    "expenses": s["total_expenses"],
                    "net_savings": s["net_savings"],
                    "savings_percentage": s["savings_percentage"],
                },
            }
        )
    else:
        observations.append(
            {
                "title": "Zero Income Recorded",
                "detail": (
                    f"No income credits were recorded in {sel_month} against "
                    f"₹{s['total_expenses']:,.2f} in net expenses."
                ),
                "category": "savings",
                "supporting_values": {
                    "income": 0.0,
                    "expenses": s["total_expenses"],
                },
            }
        )

    # 2. Month-over-month expense comparison
    if cmp["previous_expenses"] > 0 and cmp["expense_change_pct"] is not None:
        direction = "increased" if cmp["expense_change_pct"] > 0 else "decreased"
        observations.append(
            {
                "title": "Month-over-Month Expenditure Shift",
                "detail": (
                    f"Net expenses {direction} by {abs(cmp['expense_change_pct']):.1f}% "
                    f"from ₹{cmp['previous_expenses']:,.2f} in {prev_month} to "
                    f"₹{s['total_expenses']:,.2f} in {sel_month}."
                ),
                "category": "comparison",
                "supporting_values": {
                    "current_expenses": s["total_expenses"],
                    "previous_expenses": cmp["previous_expenses"],
                    "change_pct": cmp["expense_change_pct"],
                },
            }
        )

    # 3. Highest expense category
    if s["highest_expense_category"] and analytics["category_breakdown"]:
        top_cat = analytics["category_breakdown"][0]
        share = (
            (top_cat["total"] / s["total_expenses"]) * 100
            if s["total_expenses"] > 0
            else 0.0
        )
        observations.append(
            {
                "title": f"Top Spending Category: {top_cat['category']}",
                "detail": (
                    f"{top_cat['category']} accounted for ₹{top_cat['total']:,.2f} "
                    f"({share:.1f}% of your ₹{s['total_expenses']:,.2f} net expenditure in {sel_month})."
                ),
                "category": "category",
                "supporting_values": {
                    "category": top_cat["category"],
                    "amount": top_cat["total"],
                    "share_pct": round(share, 1),
                },
            }
        )

    # 4. Top merchant concentration
    if analytics["merchant_breakdown"]:
        top_m = analytics["merchant_breakdown"][0]
        observations.append(
            {
                "title": f"Highest Merchant Spend: {top_m['merchant']}",
                "detail": (
                    f"Your largest merchant outflow in {sel_month} was ₹{top_m['total']:,.2f} "
                    f"at {top_m['merchant']}."
                ),
                "category": "merchant",
                "supporting_values": {
                    "merchant": top_m["merchant"],
                    "amount": top_m["total"],
                },
            }
        )

    # 5. Refunds & transfers transparency
    if s["refunds_total"] > 0 or s["transfers_total"] > 0:
        observations.append(
            {
                "title": "Refunds & Own-Account Transfers",
                "detail": (
                    f"In {sel_month}, ₹{s['refunds_total']:,.2f} in refunds offset expenses "
                    f"and ₹{s['transfers_total']:,.2f} in transfers were excluded from income and expenditure."
                ),
                "category": "accounting",
                "supporting_values": {
                    "refunds_total": s["refunds_total"],
                    "transfers_total": s["transfers_total"],
                },
            }
        )

    return {
        "selected_month": sel_month,
        "previous_month": prev_month,
        "observations": observations,
    }


def detect_recurring_transactions(
    db: Session,
    user_id: uuid.UUID,
) -> Dict[str, Any]:
    """Identify recurring debit expenses across >= 2 distinct months without fabricating data."""
    txns = list(
        db.scalars(
            select(Transaction)
            .where(
                Transaction.user_id == user_id,
                Transaction.is_deleted.is_(False),
                Transaction.is_reconciled_duplicate.is_(False),
                Transaction.transaction_type == "debit",
                Transaction.transaction_nature != "transfer",
                Transaction.category != "Transfers",
            )
            .order_by(Transaction.transaction_date.asc())
        ).all()
    )

    grouped: Dict[str, List[Transaction]] = defaultdict(list)
    for t in txns:
        key = (t.merchant_name or t.description[:30]).strip().lower()
        if key:
            grouped[key].append(t)

    recurring_items: List[Dict[str, Any]] = []
    for key, items in grouped.items():
        months = sorted({t.transaction_date.strftime("%Y-%m") for t in items})
        if len(months) < 2:
            continue
        amounts = [float(t.amount) for t in items]
        avg_amt = mean(amounts)
        if avg_amt <= 0:
            continue
        # Check amount consistency (within +-15% of mean)
        max_dev = max(abs(a - avg_amt) / avg_amt for a in amounts)
        if max_dev > 0.15:
            continue
        latest = items[-1]
        recurring_items.append(
            {
                "merchant": latest.merchant_name or latest.description[:40],
                "category": latest.category,
                "average_amount": round(avg_amt, 2),
                "occurrence_count": len(items),
                "distinct_months": len(months),
                "cadence": "monthly" if len(months) >= 2 else "periodic",
                "last_date": latest.transaction_date.strftime("%Y-%m-%d"),
            }
        )

    recurring_items.sort(key=lambda x: x["average_amount"], reverse=True)
    estimated_monthly_total = round(sum(r["average_amount"] for r in recurring_items), 2)
    return {
        "recurring_expenses": recurring_items,
        "estimated_monthly_total": estimated_monthly_total,
        "count": len(recurring_items),
        "message": (
            f"Detected {len(recurring_items)} recurring expense pattern(s) across multiple months."
            if recurring_items
            else "No recurring multi-month expenses detected yet."
        ),
    }
