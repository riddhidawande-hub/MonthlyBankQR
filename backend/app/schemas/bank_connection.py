"""Pydantic schemas for Stage 15B secure bank connections and AA consent lifecycle."""

from datetime import datetime
from typing import List, Literal, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field


class BankConsentInitiateRequest(BaseModel):
    """Request to initiate an explicit Account Aggregator consent flow."""

    institution_name: str = Field(min_length=2, max_length=120)
    fip_id: Optional[str] = Field(default=None, max_length=80)
    masked_account: Optional[str] = Field(default=None, max_length=32)
    purpose_code: str = Field(default="EXPENSE_ANALYTICS", min_length=3, max_length=60)
    consent_days: int = Field(default=90, ge=1, le=365)


class BankConsentInitiateResponse(BaseModel):
    """Consent initiation response with provider redirect URL."""

    connection_id: uuid.UUID
    consent_handle: str
    consent_url: str
    provider: str
    status: str
    valid_until: datetime


class BankConnectionResponse(BaseModel):
    """Bank connection metadata + latest consent status and expiry."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    provider: str
    fip_id: Optional[str]
    institution_name: str
    masked_account: Optional[str]
    status: str
    consent_status: Optional[str] = None
    consent_valid_until: Optional[datetime] = None
    last_synced_at: Optional[datetime]
    next_sync_at: Optional[datetime] = None
    last_sync_status: Optional[str] = None
    last_sync_error: Optional[str]
    is_sync_paused: bool = False
    retry_count: int = 0
    created_at: datetime


class BankConnectionsOverviewResponse(BaseModel):
    """List of user's bank connections plus global provider configuration status."""

    provider_configured: bool
    provider_status: str
    connections: List[BankConnectionResponse]


class SyncAuditLogResponse(BaseModel):
    """Sanitized audit log entry for a bank connection."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    connection_id: uuid.UUID
    trigger_type: str
    status: str
    fetched_count: int
    imported_count: int
    duplicate_count: int
    failed_count: int = 0
    error_category: Optional[str] = None
    retry_count: int = 0
    error_summary: Optional[str]
    created_at: datetime


class AAWebhookPayload(BaseModel):
    """Validated Account Aggregator callback payload."""

    event_id: Optional[str] = Field(default=None, max_length=120)
    timestamp: Optional[datetime] = None
    consent_handle: str = Field(min_length=3, max_length=120)
    consent_id: Optional[str] = Field(default=None, max_length=120)
    status: Literal["active", "rejected", "expired", "revoked"]
    session_token: Optional[str] = Field(default=None, max_length=2048)


class BankConnectionActionResponse(BaseModel):
    """Result of manual sync or consent revocation."""

    connection_id: uuid.UUID
    status: str
    consent_status: Optional[str] = None
    message: str
