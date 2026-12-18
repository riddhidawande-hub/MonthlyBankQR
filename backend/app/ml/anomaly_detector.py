"""Isolation Forest and statistical anomaly detection for personal spending."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
from statistics import mean, median, stdev
from typing import Any, Dict, List, Optional
import uuid

import numpy as np
from sklearn.ensemble import IsolationForest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.spending_insight import SpendingInsight
from app.models.transaction import Transaction


def run_anomaly_detection(
    db: Session,
    user_id: uuid.UUID,
    month_str: Optional[str] = None,
) -> Dict[str, Any]:
    """Detect unusual spending patterns using Isolation Forest and statistical baselines."""
    now = datetime.now(timezone.utc)
    target_month = month_str or now.strftime("%Y-%m")

    expenses = list(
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

    if len(expenses) < 4:
        return {
            "status": "Insufficient Data",
            "analyzed_count": len(expenses),
            "anomalies_detected": 0,
            "message": "Need at least 4 active expense transactions to establish a spending baseline.",
        }

    amounts = [float(t.amount) for t in expenses]
    global_mean = mean(amounts)
    global_median = median(amounts)
    global_std = stdev(amounts) if len(amounts) > 1 else 0.0
    q1, q3 = np.percentile(amounts, [25, 75])
    iqr = float(max(q3 - q1, 1.0))

    cat_amounts: Dict[str, List[float]] = defaultdict(list)
    merchant_amounts: Dict[str, List[float]] = defaultdict(list)
    day_counts: Counter[str] = Counter()

    for t in expenses:
        amt = float(t.amount)
        cat_amounts[t.category].append(amt)
        m_key = (t.merchant_name or t.description[:30]).strip().lower()
        merchant_amounts[m_key].append(amt)
        day_counts[t.transaction_date.strftime("%Y-%m-%d")] += 1

    # Isolation Forest scoring when enough samples exist
    iforest_flags: Dict[uuid.UUID, bool] = {}
    iforest_scores: Dict[uuid.UUID, float] = {}
    if len(expenses) >= 8:
        features = []
        for t in expenses:
            amt = float(t.amount)
            c_list = cat_amounts[t.category]
            c_mean = mean(c_list) if c_list else global_mean
            c_std = stdev(c_list) if len(c_list) > 1 else max(global_std, 1.0)
            cat_z = (amt - c_mean) / max(c_std, 1.0)
            m_key = (t.merchant_name or t.description[:30]).strip().lower()
            m_mean = mean(merchant_amounts[m_key])
            m_ratio = amt / max(m_mean, 1.0)
            features.append(
                [
                    amt,
                    float(t.transaction_date.day),
                    float(t.transaction_date.weekday()),
                    cat_z,
                    m_ratio,
                ]
            )
        X = np.array(features, dtype=float)
        model = IsolationForest(
            contamination=min(0.15, max(0.05, 1.5 / len(expenses))),
            random_state=42,
        )
        preds = model.fit_predict(X)
        raw_scores = model.decision_function(X)
        for txn, pred, score in zip(expenses, preds, raw_scores):
            iforest_flags[txn.id] = int(pred) == -1
            iforest_scores[txn.id] = round(float(-score), 4)

    existing_alerts = {
        a.transaction_id: a
        for a in db.scalars(
            select(SpendingInsight).where(
                SpendingInsight.user_id == user_id,
                SpendingInsight.insight_type == "anomaly_alert",
                SpendingInsight.transaction_id.is_not(None),
            )
        ).all()
    }

    detected_count = 0
    for txn in expenses:
        amt = float(txn.amount)
        reasons: List[str] = []

        # Statistical outlier check (robust IQR + z-score, prevents false positives on tiny variances)
        is_z_outlier = (
            global_std > 0
            and amt > global_mean + 2.2 * global_std
            and amt > global_median * 1.8
        )
        is_iqr_outlier = (
            amt > float(q3) + 2.5 * iqr
            and amt > global_median * 2.5
            and (amt - global_median) >= 500.0
        )
        if is_z_outlier or is_iqr_outlier:
            reasons.append(
                f"Amount ₹{amt:,.2f} is significantly above your typical expense (median ₹{global_median:,.2f})."
            )

        # Merchant expenditure change
        m_key = (txn.merchant_name or txn.description[:30]).strip().lower()
        m_hist = merchant_amounts[m_key]
        if len(m_hist) >= 2 and amt >= mean(m_hist) * 2.0 and amt - mean(m_hist) >= 300:
            reasons.append(
                f"Spend at '{txn.merchant_name or txn.description[:25]}' is {amt / mean(m_hist):.1f}x your typical ₹{mean(m_hist):,.2f}."
            )

        # Unusual daily frequency
        d_key = txn.transaction_date.strftime("%Y-%m-%d")
        if day_counts[d_key] >= 4:
            reasons.append(
                f"Part of high-frequency activity ({day_counts[d_key]} expense transactions on {d_key})."
            )

        is_iforest = iforest_flags.get(txn.id, False)
        score = iforest_scores.get(
            txn.id,
            round((amt - global_mean) / max(global_std, 1.0), 4),
        )

        # Require either statistical reason or strong Isolation Forest outlier with meaningful amount
        is_flagged = bool(reasons) or (is_iforest and amt > global_median * 1.5)
        if is_iforest and not reasons and is_flagged:
            reasons.append(
                f"Isolation Forest flagged an unusual spending pattern (amount ₹{amt:,.2f} in {txn.category})."
            )

        txn.is_anomaly = is_flagged
        txn.anomaly_score = score

        if is_flagged:
            detected_count += 1
            if txn.id not in existing_alerts:
                severity = "critical" if amt > global_mean + 3 * max(global_std, 1.0) else "warning"
                alert = SpendingInsight(
                    user_id=user_id,
                    insight_type="anomaly_alert",
                    title=f"Unusual {txn.category} Spend: ₹{amt:,.2f}",
                    summary=" ".join(reasons) + " (Statistical review suggested; not confirmed fraud.)",
                    severity=severity,
                    period_month=txn.transaction_date.strftime("%Y-%m"),
                    transaction_id=txn.id,
                    is_dismissed=False,
                    metrics_json={
                        "amount": amt,
                        "anomaly_score": score,
                        "category": txn.category,
                        "merchant": txn.merchant_name,
                        "transaction_date": txn.transaction_date.isoformat(),
                    },
                )
                db.add(alert)

    # Category-level month-over-month spike check
    curr_cat: Dict[str, float] = defaultdict(float)
    prev_cat: Dict[str, float] = defaultdict(float)
    y, m = map(int, target_month.split("-"))
    prev_month = f"{y - 1:04d}-12" if m == 1 else f"{y:04d}-{m - 1:02d}"

    for txn in expenses:
        ym = txn.transaction_date.strftime("%Y-%m")
        if ym == target_month:
            curr_cat[txn.category] += float(txn.amount)
        elif ym == prev_month:
            prev_cat[txn.category] += float(txn.amount)

    existing_cat_titles = {
        a.title
        for a in db.scalars(
            select(SpendingInsight).where(
                SpendingInsight.user_id == user_id,
                SpendingInsight.insight_type == "category_spike",
                SpendingInsight.period_month == target_month,
            )
        ).all()
    }
    for cat, curr_val in curr_cat.items():
        prev_val = prev_cat.get(cat, 0.0)
        if prev_val > 0 and curr_val >= prev_val * 1.5 and (curr_val - prev_val) >= 500:
            title = f"{cat} Spending Increase in {target_month}"
            if title not in existing_cat_titles:
                pct = ((curr_val - prev_val) / prev_val) * 100
                db.add(
                    SpendingInsight(
                        user_id=user_id,
                        insight_type="category_spike",
                        title=title,
                        summary=(
                            f"{cat} spending rose from ₹{prev_val:,.2f} in {prev_month} "
                            f"to ₹{curr_val:,.2f} in {target_month} (+{pct:.1f}%)."
                        ),
                        severity="warning",
                        period_month=target_month,
                        metrics_json={
                            "category": cat,
                            "current": curr_val,
                            "previous": prev_val,
                            "change_pct": round(pct, 2),
                        },
                    )
                )

    db.commit()
    return {
        "status": "Completed",
        "analyzed_count": len(expenses),
        "anomalies_detected": detected_count,
        "message": f"Analyzed {len(expenses)} active expense transactions.",
    }
