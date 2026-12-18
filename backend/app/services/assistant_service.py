"""Grounded AI Financial Assistant backed by authenticated Python financial calculations."""

from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional
import uuid

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.ml.spending_forecaster import compute_spending_forecast
from app.models.assistant_message import AssistantMessage
from app.services.analytics import compute_overview_analytics
from app.services.budget_service import (
    generate_budget_recommendations,
    get_budgets_with_utilization,
)
from app.services.categorizer import TRANSACTION_CATEGORIES
from app.services.insights_service import detect_recurring_transactions


def _format_currency(val: float) -> str:
    return f"₹{val:,.2f}"


def _optional_llm_rephrase(
    question: str,
    grounded_facts: str,
    allow_external_llm: bool,
) -> tuple[str, bool]:
    """Optionally polish explanation via configured external LLM ONLY with explicit consent."""
    settings = get_settings()
    if not allow_external_llm or not settings.LLM_API_KEY or not settings.LLM_PROVIDER:
        return grounded_facts, False

    if settings.LLM_PROVIDER.lower() != "openai":
        return grounded_facts, False

    try:
        model = settings.LLM_MODEL or "gpt-4o-mini"
        with httpx.Client(timeout=8.0) as client:
            resp = client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {settings.LLM_API_KEY}"},
                json={
                    "model": model,
                    "temperature": 0.1,
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "You are a financial assistant. Rephrase ONLY the provided "
                                "verified facts concisely. Never invent numbers."
                            ),
                        },
                        {
                            "role": "user",
                            "content": f"Question: {question}\n\nVerified Facts:\n{grounded_facts}",
                        },
                    ],
                },
            )
            if resp.status_code == 200:
                content = resp.json()["choices"][0]["message"]["content"].strip()
                if content:
                    return content, True
    except Exception:
        pass
    return grounded_facts, False


def answer_financial_question(
    db: Session,
    user_id: uuid.UUID,
    question: str,
    month_str: Optional[str] = None,
    allow_external_llm: bool = False,
) -> Dict[str, Any]:
    """Answer user's financial question using authenticated Python analytics & persistence."""
    now = datetime.now(timezone.utc)
    target_month = month_str or now.strftime("%Y-%m")
    q_lower = question.strip().lower()

    # Load recent conversation history for follow-up context
    prior_turns = list(
        db.scalars(
            select(AssistantMessage)
            .where(AssistantMessage.user_id == user_id)
            .order_by(AssistantMessage.created_at.desc())
            .limit(4)
        ).all()
    )
    prior_context = " ".join(t.content.lower() for t in prior_turns if t.role == "user")

    analytics = compute_overview_analytics(db, user_id, month_str=target_month)
    s = analytics["summary"]
    cmp = analytics["comparison"]
    budgets = get_budgets_with_utilization(db, user_id, month_str=target_month)

    supporting: Dict[str, Any] = {
        "selected_month": target_month,
        "transaction_count": s["transaction_count"],
    }

    # Check if user asked about a specific category
    matched_category = next(
        (cat for cat in TRANSACTION_CATEGORIES if cat.lower() in q_lower), None
    )

    if s["transaction_count"] == 0 and not any(
        kw in q_lower for kw in ("budget", "limit", "predict", "forecast")
    ):
        answer_text = (
            f"No active transactions were found for {target_month}. "
            "Please upload a bank/UPI statement or add manual transactions first."
        )
    elif matched_category:
        cat_map = {c["category"]: c["total"] for c in analytics["category_breakdown"]}
        diff_map = {c["category"]: c for c in cmp["category_differences"]}
        spent_val = cat_map.get(matched_category, 0.0)
        diff_info = diff_map.get(matched_category)
        answer_text = (
            f"In {target_month}, your net spending in {matched_category} is "
            f"{_format_currency(spent_val)}."
        )
        if diff_info:
            answer_text += (
                f" In {analytics['previous_month']}, it was "
                f"{_format_currency(diff_info['previous'])} "
                f"(change: {_format_currency(diff_info['difference'])})."
            )
        supporting["category"] = matched_category
        supporting["amount"] = spent_val
    elif any(kw in q_lower for kw in ("recurring", "subscription", "repeat", "regular")):
        rec = detect_recurring_transactions(db, user_id)
        items = rec["recurring_expenses"]
        if not items:
            answer_text = rec["message"]
        else:
            top_items = ", ".join(
                f"{item['merchant']} (~{_format_currency(item['average_amount'])}/mo)"
                for item in items[:5]
            )
            answer_text = (
                f"Detected {rec['count']} recurring expense(s) totaling ~"
                f"{_format_currency(rec['estimated_monthly_total'])}/month: {top_items}."
            )
        supporting["recurring_count"] = rec["count"]
        supporting["estimated_monthly_total"] = rec["estimated_monthly_total"]
    elif any(kw in q_lower for kw in ("predict", "forecast", "next month", "month-end", "project")):
        forecast = compute_spending_forecast(
            db, user_id, month_str=target_month, persist_metadata=False
        )
        if forecast["status"] == "Insufficient History":
            answer_text = forecast["message"]
        else:
            answer_text = (
                f"For {target_month}, actual expenses to date are "
                f"{_format_currency(forecast['actual_expenses'])}. "
                f"Using {forecast['method_used']}, projected month-end expenditure is "
                f"{_format_currency(forecast['predicted_month_end_expenses'])} and "
                f"projected savings are {_format_currency(forecast['predicted_savings'])}."
            )
            if forecast["predicted_next_month_expenses"] is not None:
                answer_text += (
                    f" Next month's estimated expenditure is "
                    f"{_format_currency(forecast['predicted_next_month_expenses'])}."
                )
        supporting["forecast"] = {
            "status": forecast["status"],
            "predicted_month_end_expenses": forecast["predicted_month_end_expenses"],
            "method_used": forecast["method_used"],
        }
    elif any(kw in q_lower for kw in ("budget", "limit", "remaining", "overrun", "recommend")):
        recs = generate_budget_recommendations(db, user_id, month_str=target_month)
        if not budgets["budgets"]:
            answer_text = (
                f"You have no monthly budgets configured for {target_month}. "
                f"Your current net expenses are {_format_currency(s['total_expenses'])}. "
            )
        else:
            parts = [
                f"{b['category']}: {_format_currency(b['actual_spent'])} / "
                f"{_format_currency(b['monthly_limit'])} ({b['utilization_pct']:.1f}%, {b['status']})"
                for b in budgets["budgets"]
            ]
            answer_text = f"Budget status for {target_month}: " + "; ".join(parts) + "."
        if recs["recommendations"]:
            answer_text += f" Top recommendation: {recs['recommendations'][0]['detail']}"
        supporting["budgets_count"] = len(budgets["budgets"])
    elif any(kw in q_lower for kw in ("merchant", "store", "shop", "who", "where")):
        if not analytics["merchant_breakdown"]:
            answer_text = f"No merchant spending was recorded in {target_month}."
        else:
            top_m = analytics["merchant_breakdown"][:3]
            formatted = ", ".join(
                f"{m['merchant']} ({_format_currency(m['total'])})" for m in top_m
            )
            answer_text = f"Top merchants by spending in {target_month}: {formatted}."
        supporting["merchants"] = analytics["merchant_breakdown"][:3]
    elif any(kw in q_lower for kw in ("previous", "last month", "compare", "comparison", "increase", "higher", "why")):
        diff_exp = s["total_expenses"] - cmp["previous_expenses"]
        pct_str = (
            f"{cmp['expense_change_pct']:+.1f}%"
            if cmp["expense_change_pct"] is not None
            else "N/A"
        )
        answer_text = (
            f"Comparing {target_month} to {analytics['previous_month']}: "
            f"expenses changed from {_format_currency(cmp['previous_expenses'])} to "
            f"{_format_currency(s['total_expenses'])} ({_format_currency(diff_exp)}, {pct_str}). "
            f"Income changed from {_format_currency(cmp['previous_income'])} to "
            f"{_format_currency(s['total_income'])}."
        )
        top_increases = [
            d for d in cmp["category_differences"] if d["difference"] > 0
        ]
        top_increases.sort(key=lambda d: d["difference"], reverse=True)
        if top_increases:
            lead = top_increases[0]
            answer_text += (
                f" Largest category increase: {lead['category']} "
                f"(+{_format_currency(lead['difference'])})."
            )
        supporting["comparison"] = {
            "previous_expenses": cmp["previous_expenses"],
            "current_expenses": s["total_expenses"],
        }
    elif any(kw in q_lower for kw in ("saving", "savings", "income", "earn")):
        rate_str = (
            f"{s['savings_percentage']:.1f}%"
            if s["savings_percentage"] is not None
            else "N/A (zero income)"
        )
        answer_text = (
            f"In {target_month}, your income is {_format_currency(s['total_income'])}, "
            f"net expenses are {_format_currency(s['total_expenses'])}, and net savings are "
            f"{_format_currency(s['net_savings'])} (savings rate: {rate_str})."
        )
        supporting["income"] = s["total_income"]
        supporting["net_savings"] = s["net_savings"]
    elif "how about" in q_lower or "what about" in q_lower:
        # Follow-up fallback referencing prior context
        answer_text = (
            f"For {target_month} (based on your recent inquiry), total income is "
            f"{_format_currency(s['total_income'])}, net expenses are "
            f"{_format_currency(s['total_expenses'])}, and top category is "
            f"{s['highest_expense_category'] or 'None'}."
        )
        if prior_context:
            supporting["followup_context_used"] = True
    else:
        # General monthly summary + top category
        answer_text = (
            f"Summary for {target_month} ({s['transaction_count']} active transactions): "
            f"Income {_format_currency(s['total_income'])}, Net Expenses "
            f"{_format_currency(s['total_expenses'])}, Net Savings "
            f"{_format_currency(s['net_savings'])}. "
            f"Highest expense category: {s['highest_expense_category'] or 'None'}."
        )
        supporting["summary"] = s

    final_answer, llm_used = _optional_llm_rephrase(
        question, answer_text, allow_external_llm
    )

    user_msg = AssistantMessage(
        user_id=user_id,
        role="user",
        content=question.strip(),
        selected_month=target_month,
        llm_used=False,
    )
    assistant_msg = AssistantMessage(
        user_id=user_id,
        role="assistant",
        content=final_answer,
        selected_month=target_month,
        llm_used=llm_used,
        supporting_data_json=supporting,
    )
    db.add(user_msg)
    db.add(assistant_msg)
    db.commit()
    db.refresh(assistant_msg)

    return {
        "message_id": assistant_msg.id,
        "answer": final_answer,
        "selected_month": target_month,
        "llm_used": llm_used,
        "supporting_data": supporting,
        "created_at": assistant_msg.created_at,
    }


def get_assistant_history(
    db: Session, user_id: uuid.UUID, limit: int = 30
) -> List[AssistantMessage]:
    """Return user's persisted assistant conversation history in chronological order."""
    rows = list(
        db.scalars(
            select(AssistantMessage)
            .where(AssistantMessage.user_id == user_id)
            .order_by(AssistantMessage.created_at.desc())
            .limit(limit)
        ).all()
    )
    return list(reversed(rows))
