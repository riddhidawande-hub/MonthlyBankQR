"""Financial analytics calculations, month-over-month comparisons, and trend series."""

from calendar import monthrange
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.transaction import Transaction


def _previous_month(year: int, month: int) -> Tuple[int, int]:
    """Return (year, month) for the calendar month before (year, month)."""
    if month == 1:
        return year - 1, 12
    return year, month - 1


def _shift_month(year: int, month: int, delta: int) -> Tuple[int, int]:
    """Shift (year, month) by delta months."""
    total = year * 12 + (month - 1) + delta
    return total // 12, (total % 12) + 1


def _pct_change(current: Decimal, previous: Decimal) -> Optional[float]:
    """Compute percentage change safely without dividing by zero."""
    if previous == Decimal("0.00"):
        return None if current > Decimal("0.00") else 0.0
    return round(float(((current - previous) / previous) * Decimal("100")), 2)


def _aggregate_transactions(txns: List[Transaction]) -> Dict[str, Any]:
    """Apply Stage 5 rules for income, expenses, refunds, transfers, and closing balance."""
    total_income = Decimal("0.00")
    gross_expenses = Decimal("0.00")
    refunds_total = Decimal("0.00")
    transfers_total = Decimal("0.00")
    debit_total = Decimal("0.00")
    credit_total = Decimal("0.00")
    debit_count = 0
    credit_count = 0

    cat_totals: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    merchant_totals: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))

    for txn in txns:
        amt = Decimal(txn.amount)
        if txn.transaction_type == "debit":
            debit_total += amt
            debit_count += 1
        else:
            credit_total += amt
            credit_count += 1

        if txn.transaction_nature == "transfer" or txn.category == "Transfers":
            transfers_total += amt
            continue

        if txn.transaction_nature in ("refund", "reversal"):
            if txn.transaction_type == "credit":
                refunds_total += amt
                if txn.category != "Other":
                    cat_totals[txn.category] -= amt
            elif txn.transaction_type == "debit":
                total_income = max(Decimal("0.00"), total_income - amt)
            continue

        if txn.transaction_type == "credit":
            total_income += amt
        else:
            gross_expenses += amt
            cat_totals[txn.category] += amt
            merchant_label = (txn.merchant_name or txn.description[:35]).strip()
            if merchant_label:
                merchant_totals[merchant_label] += amt

    net_expenses = max(Decimal("0.00"), gross_expenses - refunds_total)
    net_savings = total_income - net_expenses
    savings_pct: Optional[float] = (
        round(float((net_savings / total_income) * Decimal("100")), 2)
        if total_income > Decimal("0.00")
        else None
    )

    # Latest closing balance if reliably present
    closing_balance: Optional[Decimal] = None
    ordered = sorted(
        txns,
        key=lambda t: (t.transaction_date, t.created_at),
        reverse=True,
    )
    for txn in ordered:
        if txn.balance is not None:
            closing_balance = Decimal(txn.balance).quantize(Decimal("0.01"))
            break

    category_breakdown = [
        {"category": cat, "total": float(max(Decimal("0.00"), val).quantize(Decimal("0.01")))}
        for cat, val in sorted(cat_totals.items(), key=lambda x: x[1], reverse=True)
        if val > Decimal("0.00")
    ]

    merchant_breakdown = [
        {"merchant": m, "total": float(val.quantize(Decimal("0.01")))}
        for m, val in sorted(merchant_totals.items(), key=lambda x: x[1], reverse=True)[:8]
    ]

    return {
        "total_income": total_income.quantize(Decimal("0.01")),
        "total_expenses": net_expenses.quantize(Decimal("0.01")),
        "net_savings": net_savings.quantize(Decimal("0.01")),
        "savings_percentage": savings_pct,
        "refunds_total": refunds_total.quantize(Decimal("0.01")),
        "transfers_total": transfers_total.quantize(Decimal("0.01")),
        "transaction_count": len(txns),
        "closing_balance": closing_balance,
        "highest_expense_category": (
            category_breakdown[0]["category"] if category_breakdown else None
        ),
        "category_breakdown": category_breakdown,
        "merchant_breakdown": merchant_breakdown,
        "debit_vs_credit": {
            "debit_total": float(debit_total.quantize(Decimal("0.01"))),
            "credit_total": float(credit_total.quantize(Decimal("0.01"))),
            "debit_count": debit_count,
            "credit_count": credit_count,
        },
    }


def compute_overview_analytics(
    db: Session,
    user_id: uuid.UUID,
    month_str: Optional[str] = None,
    reference_now: Optional[datetime] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    category: Optional[str] = None,
    source_origin: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute Stage 5/18 overview metrics, MoM & elapsed-period comparisons, daily & 6-month trends."""
    now = reference_now or datetime.now(timezone.utc)
    if month_str:
        parts = month_str.split("-")
        year, month = int(parts[0]), int(parts[1])
    else:
        year, month = now.year, now.month

    target_month_key = f"{year:04d}-{month:02d}"
    prev_y, prev_m = _previous_month(year, month)
    prev_month_key = f"{prev_y:04d}-{prev_m:02d}"

    conditions = [
        Transaction.user_id == user_id,
        Transaction.is_deleted.is_(False),
        Transaction.is_reconciled_duplicate.is_(False),
    ]
    if category and category.strip():
        conditions.append(Transaction.category == category.strip())
    if source_origin and source_origin.strip():
        conditions.append(Transaction.source_origin == source_origin.strip())

    # Fetch all active (non-deleted, non-reconciled-duplicate) transactions for this user
    active_txns = list(
        db.scalars(
            select(Transaction)
            .where(*conditions)
            .order_by(Transaction.transaction_date.desc(), Transaction.created_at.desc())
        ).all()
    )

    by_month: Dict[str, List[Transaction]] = defaultdict(list)
    for txn in active_txns:
        by_month[txn.transaction_date.strftime("%Y-%m")].append(txn)

    if date_from or date_to:
        df_date = date_from.date() if isinstance(date_from, datetime) else date_from
        dt_date = date_to.date() if isinstance(date_to, datetime) else date_to
        curr_txns = [
            t
            for t in active_txns
            if (df_date is None or t.transaction_date.date() >= df_date)
            and (dt_date is None or t.transaction_date.date() <= dt_date)
        ]
    else:
        curr_txns = by_month.get(target_month_key, [])
    prev_txns = by_month.get(prev_month_key, [])

    curr_agg = _aggregate_transactions(curr_txns)
    prev_agg = _aggregate_transactions(prev_txns)

    # Category-wise differences
    curr_cat_map = {c["category"]: Decimal(str(c["total"])) for c in curr_agg["category_breakdown"]}
    prev_cat_map = {c["category"]: Decimal(str(c["total"])) for c in prev_agg["category_breakdown"]}
    all_cats = sorted(set(curr_cat_map.keys()) | set(prev_cat_map.keys()))
    category_diffs = []
    for cat in all_cats:
        c_val = curr_cat_map.get(cat, Decimal("0.00"))
        p_val = prev_cat_map.get(cat, Decimal("0.00"))
        category_diffs.append(
            {
                "category": cat,
                "current": float(c_val),
                "previous": float(p_val),
                "difference": float(c_val - p_val),
                "change_pct": _pct_change(c_val, p_val),
            }
        )

    # Equivalent elapsed period comparison for incomplete months
    is_incomplete_month = year == now.year and month == now.month
    days_in_curr = monthrange(year, month)[1]
    elapsed_days = min(now.day, days_in_curr) if is_incomplete_month else days_in_curr

    curr_elapsed = [t for t in curr_txns if t.transaction_date.day <= elapsed_days]
    prev_elapsed = [t for t in prev_txns if t.transaction_date.day <= elapsed_days]
    curr_elapsed_agg = _aggregate_transactions(curr_elapsed)
    prev_elapsed_agg = _aggregate_transactions(prev_elapsed)

    # 6-month series ending at target_month
    six_month_series = []
    for offset in range(-5, 1):
        sy, sm = _shift_month(year, month, offset)
        s_key = f"{sy:04d}-{sm:02d}"
        s_agg = _aggregate_transactions(by_month.get(s_key, []))
        six_month_series.append(
            {
                "month": s_key,
                "income": float(s_agg["total_income"]),
                "expense": float(s_agg["total_expenses"]),
                "savings": float(s_agg["net_savings"]),
            }
        )

    by_day: Dict[str, List[Transaction]] = defaultdict(list)
    for txn in curr_txns:
        by_day[txn.transaction_date.strftime("%Y-%m-%d")].append(txn)
    daily_series = []
    for day_key in sorted(by_day.keys()):
        d_agg = _aggregate_transactions(by_day[day_key])
        daily_series.append(
            {
                "date": day_key,
                "income": float(d_agg["total_income"]),
                "expense": float(d_agg["total_expenses"]),
            }
        )

    return {
        "selected_month": target_month_key,
        "previous_month": prev_month_key,
        "is_incomplete_month": is_incomplete_month,
        "elapsed_days": elapsed_days,
        "summary": {
            "total_income": float(curr_agg["total_income"]),
            "total_expenses": float(curr_agg["total_expenses"]),
            "net_savings": float(curr_agg["net_savings"]),
            "savings_percentage": curr_agg["savings_percentage"],
            "refunds_total": float(curr_agg["refunds_total"]),
            "transfers_total": float(curr_agg["transfers_total"]),
            "transaction_count": curr_agg["transaction_count"],
            "closing_balance": (
                float(curr_agg["closing_balance"])
                if curr_agg["closing_balance"] is not None
                else None
            ),
            "highest_expense_category": curr_agg["highest_expense_category"],
        },
        "comparison": {
            "previous_income": float(prev_agg["total_income"]),
            "previous_expenses": float(prev_agg["total_expenses"]),
            "previous_savings": float(prev_agg["net_savings"]),
            "income_change_pct": _pct_change(
                curr_agg["total_income"], prev_agg["total_income"]
            ),
            "expense_change_pct": _pct_change(
                curr_agg["total_expenses"], prev_agg["total_expenses"]
            ),
            "savings_change_pct": _pct_change(
                curr_agg["net_savings"], prev_agg["net_savings"]
            ),
            "category_differences": category_diffs,
        },
        "elapsed_comparison": {
            "elapsed_days": elapsed_days,
            "current_income": float(curr_elapsed_agg["total_income"]),
            "previous_income": float(prev_elapsed_agg["total_income"]),
            "current_expenses": float(curr_elapsed_agg["total_expenses"]),
            "previous_expenses": float(prev_elapsed_agg["total_expenses"]),
            "current_savings": float(curr_elapsed_agg["net_savings"]),
            "previous_savings": float(prev_elapsed_agg["net_savings"]),
            "income_change_pct": _pct_change(
                curr_elapsed_agg["total_income"], prev_elapsed_agg["total_income"]
            ),
            "expense_change_pct": _pct_change(
                curr_elapsed_agg["total_expenses"], prev_elapsed_agg["total_expenses"]
            ),
        },
        "category_breakdown": curr_agg["category_breakdown"],
        "merchant_breakdown": curr_agg["merchant_breakdown"],
        "debit_vs_credit": curr_agg["debit_vs_credit"],
        "six_month_series": six_month_series,
        "daily_series": daily_series,
        "latest_transactions": curr_txns[:10],
    }
