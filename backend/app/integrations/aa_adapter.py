"""Provider-independent Account Aggregator adapter interface and unconfigured guard."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Mapping, Optional
import uuid

from app.core.config import get_settings


class ProviderNotConfiguredError(RuntimeError):
    """Raised when no authorized Account Aggregator provider is configured."""


@dataclass(frozen=True)
class ConsentRequestPayload:
    user_id: uuid.UUID
    fip_id: Optional[str]
    institution_name: str
    purpose_code: str
    valid_from: datetime
    valid_until: datetime
    redirect_url: str


@dataclass(frozen=True)
class ConsentInitiationResult:
    consent_handle: str
    consent_url: str
    provider: str


class AccountAggregatorAdapter(ABC):
    """Abstract interface for RBI Account Aggregator / authorized FIU-TSP providers."""

    provider_name: str = "unconfigured"

    @abstractmethod
    def create_consent_request(
        self, payload: ConsentRequestPayload
    ) -> ConsentInitiationResult:
        """Initiate an explicit customer consent request with the AA provider."""

    @abstractmethod
    def verify_webhook_signature(
        self, headers: Mapping[str, str], raw_body: bytes
    ) -> bool:
        """Verify authenticity and integrity of an incoming provider callback."""

    @abstractmethod
    def get_consent_status(self, consent_handle: str) -> Dict[str, Any]:
        """Query current consent lifecycle status from the provider."""

    @abstractmethod
    def create_fi_session(
        self, consent_id: str, date_from: datetime, date_to: datetime
    ) -> str:
        """Create an encrypted financial information (FI) data session."""

    @abstractmethod
    def fetch_fi_data(self, session_id: str) -> List[Dict[str, Any]]:
        """Retrieve authorized bank statement entries for a completed FI session."""

    @abstractmethod
    def revoke_consent(self, consent_id: str) -> bool:
        """Revoke an active consent at the AA provider."""


class UnconfiguredAAAdapter(AccountAggregatorAdapter):
    """Safe default adapter when no authorized AA/TSP provider is configured."""

    provider_name = "unconfigured"

    def _fail(self) -> None:
        raise ProviderNotConfiguredError(
            "Provider Not Configured. An authorized RBI Account Aggregator / FIU-TSP integration is not configured."
        )

    def create_consent_request(
        self, payload: ConsentRequestPayload
    ) -> ConsentInitiationResult:
        self._fail()

    def verify_webhook_signature(
        self, headers: Mapping[str, str], raw_body: bytes
    ) -> bool:
        return False

    def get_consent_status(self, consent_handle: str) -> Dict[str, Any]:
        self._fail()

    def create_fi_session(
        self, consent_id: str, date_from: datetime, date_to: datetime
    ) -> str:
        self._fail()

    def fetch_fi_data(self, session_id: str) -> List[Dict[str, Any]]:
        self._fail()

    def revoke_consent(self, consent_id: str) -> bool:
        self._fail()


def get_aa_adapter(_provider: Optional[str] = None) -> AccountAggregatorAdapter:
    """Return configured AA adapter or UnconfiguredAAAdapter if none is active."""
    settings = get_settings()
    if not settings.AA_PROVIDER.strip():
        return UnconfiguredAAAdapter()
    return UnconfiguredAAAdapter()
