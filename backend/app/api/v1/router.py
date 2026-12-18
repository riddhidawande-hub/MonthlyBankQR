"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1 import (
    ai_lab,
    analytics,
    assistant,
    auth,
    bank_connections,
    budgets,
    forecasts,
    goals,
    health,
    insights,
    payment_sources,
    qr,
    reconciliation,
    reports,
    scheduler,
    statements,
    transactions,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(payment_sources.router)
api_router.include_router(statements.router)
api_router.include_router(transactions.router)
api_router.include_router(analytics.router)
api_router.include_router(insights.router)
api_router.include_router(assistant.router)
api_router.include_router(forecasts.router)
api_router.include_router(budgets.router)
api_router.include_router(reports.router)
api_router.include_router(qr.router)
api_router.include_router(scheduler.router)
api_router.include_router(ai_lab.router)
api_router.include_router(bank_connections.router)
api_router.include_router(reconciliation.router)
api_router.include_router(goals.router)
