"""PaymentSource schemas (metadata only, never banking credentials)."""

import uuid
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class PaymentSourceCreate(BaseModel):
    """Payload to register a payment source label."""

    source_name: str = Field(min_length=2, max_length=100)
    source_type: Literal["bank_account", "credit_card", "upi_handle", "wallet"]
    institution_name: Optional[str] = Field(default=None, max_length=100)
    masked_identifier: Optional[str] = Field(default=None, max_length=32)
    currency: str = Field(default="INR", min_length=3, max_length=10)


class PaymentSourceResponse(BaseModel):
    """Serialized payment source owned by the authenticated user."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    source_name: str
    source_type: str
    institution_name: Optional[str]
    masked_identifier: Optional[str]
    currency: str
    is_active: bool
    created_at: datetime
