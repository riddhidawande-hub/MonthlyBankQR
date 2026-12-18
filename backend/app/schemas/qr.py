"""Pydantic schemas for QR generation, management, and privacy-preserving public verification."""

from datetime import datetime
from typing import Optional
import uuid

from pydantic import BaseModel, ConfigDict


class QRGenerateRequest(BaseModel):
    """Request to generate a verification QR code for a finalized report."""

    report_id: uuid.UUID


class QRTokenResponse(BaseModel):
    """Public-safe QR metadata for the authenticated owner (omits hashes & server paths)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    report_id: Optional[uuid.UUID]
    report_month: Optional[str]
    report_version: Optional[int]
    status: str
    is_development_only: bool
    revoked_at: Optional[datetime]
    last_verified_at: Optional[datetime]
    created_at: datetime
    verification_url: Optional[str] = None


class PublicQRVerifyResponse(BaseModel):
    """Minimal privacy-preserving public verification result."""

    status: str  # valid, revoked, invalid
    report_month: Optional[str]
    report_type: Optional[str]
    report_version: Optional[int]
    integrity_passed: bool
    verified_at: datetime
    is_development_only: Optional[bool]
    message: str
