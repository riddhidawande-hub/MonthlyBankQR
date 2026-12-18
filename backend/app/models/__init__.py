"""Export all SQLAlchemy ORM models so metadata is registered."""

from app.models.aa_consent import AAConsent
from app.models.assistant_message import AssistantMessage
from app.models.bank_connection import BankConnection
from app.models.budget import Budget
from app.models.payment_source import PaymentSource
from app.models.qr_token import QRToken
from app.models.reconciliation_match import ReconciliationMatch
from app.models.report import Report
from app.models.revoked_token import RevokedToken
from app.models.savings_goal import SavingsGoal
from app.models.schedule_config import ScheduleConfig
from app.models.scheduled_job_run import ScheduledJobRun
from app.models.spending_insight import SpendingInsight
from app.models.statement import Statement
from app.models.sync_audit_log import SyncAuditLog
from app.models.transaction import Transaction
from app.models.user import User

__all__ = [
    "AAConsent",
    "AssistantMessage",
    "BankConnection",
    "Budget",
    "PaymentSource",
    "QRToken",
    "ReconciliationMatch",
    "Report",
    "RevokedToken",
    "SavingsGoal",
    "ScheduleConfig",
    "ScheduledJobRun",
    "SpendingInsight",
    "Statement",
    "SyncAuditLog",
    "Transaction",
    "User",
]
