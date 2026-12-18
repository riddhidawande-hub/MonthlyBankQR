"""Protected Stage 15B secure bank connection, consent, webhook, and audit endpoints."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
from typing import Annotated, Dict, List, Set
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ensure_resource_owner, get_current_user
from app.core.config import get_settings
from app.core.encryption import encrypt_secret, validate_encryption_ready
from app.core.logging_config import sanitize_log_text
from app.core.rate_limit import ScopedRateLimitShim, enforce_rate_limit, get_client_ip
from app.db.session import get_db
from app.integrations.aa_adapter import (
    ConsentRequestPayload,
    ProviderNotConfiguredError,
    get_aa_adapter,
)
from app.models.aa_consent import AAConsent
from app.models.bank_connection import BankConnection
from app.models.sync_audit_log import SyncAuditLog
from app.models.user import User
from app.services.bank_sync_service import (
    compute_next_sync_ist,
    sync_bank_connection_records,
)
from app.schemas.bank_connection import (
    AAWebhookPayload,
    BankConnectionActionResponse,
    BankConnectionResponse,
    BankConnectionsOverviewResponse,
    BankConsentInitiateRequest,
    BankConsentInitiateResponse,
    SyncAuditLogResponse,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/bank-connections", tags=["Bank Connections"])

# Shared Redis-backed sliding-window rate limiters (per user/IP)
_RATE_WINDOW_SEC = 60
_USER_ACTION_MAX = 20
_WEBHOOK_MAX = 60
_user_hits = ScopedRateLimitShim("bc_user")
_webhook_hits = ScopedRateLimitShim("bc_webhook")
_seen_webhook_events: Set[str] = set()
_MAX_SEEN_EVENTS = 5000
_REPLAY_MAX_AGE_SEC = 300


def _enforce_rate_limit(bucket: ScopedRateLimitShim, key: str, max_hits: int) -> None:
    enforce_rate_limit(
        bucket.scope,
        key,
        max_requests=max_hits,
        window_seconds=_RATE_WINDOW_SEC,
    )


def _latest_consent(db: Session, connection_id: uuid.UUID) -> AAConsent | None:
    return db.scalar(
        select(AAConsent)
        .where(AAConsent.connection_id == connection_id)
        .order_by(AAConsent.created_at.desc())
        .limit(1)
    )


def _to_connection_response(db: Session, conn: BankConnection) -> BankConnectionResponse:
    consent = _latest_consent(db, conn.id)
    now = datetime.now(timezone.utc)
    consent_status = consent.status if consent else None
    if (
        consent is not None
        and consent.status == "active"
        and consent.valid_until is not None
        and consent.valid_until.replace(tzinfo=consent.valid_until.tzinfo or timezone.utc) <= now
    ):
        consent_status = "expired"
    return BankConnectionResponse(
        id=conn.id,
        provider=conn.provider,
        fip_id=conn.fip_id,
        institution_name=conn.institution_name,
        masked_account=conn.masked_account,
        status=conn.status,
        consent_status=consent_status,
        consent_valid_until=consent.valid_until if consent else None,
        last_synced_at=conn.last_synced_at,
        next_sync_at=conn.next_sync_at,
        last_sync_status=conn.last_sync_status,
        last_sync_error=conn.last_sync_error,
        is_sync_paused=conn.is_sync_paused,
        retry_count=conn.retry_count,
        created_at=conn.created_at,
    )


@router.get("", response_model=BankConnectionsOverviewResponse)
def list_bank_connections(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> BankConnectionsOverviewResponse:
    """List user's bank connections and whether an authorized AA provider is configured."""
    settings = get_settings()
    adapter = get_aa_adapter()
    configured = bool(settings.AA_PROVIDER.strip()) and adapter.provider_name != "unconfigured"
    rows = list(
        db.scalars(
            select(BankConnection)
            .where(BankConnection.user_id == current_user.id)
            .order_by(BankConnection.created_at.desc())
        ).all()
    )
    return BankConnectionsOverviewResponse(
        provider_configured=configured,
        provider_status=adapter.provider_name if configured else "Provider Not Configured",
        connections=[_to_connection_response(db, row) for row in rows],
    )


@router.post(
    "/consent",
    response_model=BankConsentInitiateResponse,
    status_code=status.HTTP_201_CREATED,
)
def initiate_bank_consent(
    payload: BankConsentInitiateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> BankConsentInitiateResponse:
    """Initiate an explicit AA consent request. Returns HTTP 503 if no provider is configured."""
    _enforce_rate_limit(_user_hits, str(current_user.id), _USER_ACTION_MAX)
    try:
        validate_encryption_ready(required=True)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    settings = get_settings()
    adapter = get_aa_adapter()
    now = datetime.now(timezone.utc)
    valid_until = now + timedelta(days=payload.consent_days)

    try:
        initiation = adapter.create_consent_request(
            ConsentRequestPayload(
                user_id=current_user.id,
                fip_id=payload.fip_id,
                institution_name=payload.institution_name,
                purpose_code=payload.purpose_code,
                valid_from=now,
                valid_until=valid_until,
                redirect_url=f"{settings.APP_BASE_URL.rstrip('/')}/bank-callback",
            )
        )
    except ProviderNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    conn = BankConnection(
        user_id=current_user.id,
        provider=initiation.provider,
        fip_id=payload.fip_id,
        institution_name=payload.institution_name,
        masked_account=payload.masked_account,
        status="pending_consent",
    )
    db.add(conn)
    db.flush()

    consent = AAConsent(
        user_id=current_user.id,
        connection_id=conn.id,
        consent_handle=initiation.consent_handle,
        purpose_code=payload.purpose_code,
        status="pending",
        valid_from=now,
        valid_until=valid_until,
    )
    db.add(consent)
    db.add(
        SyncAuditLog(
            user_id=current_user.id,
            connection_id=conn.id,
            trigger_type="manual",
            status="started",
        )
    )
    db.commit()
    db.refresh(conn)

    return BankConsentInitiateResponse(
        connection_id=conn.id,
        consent_handle=consent.consent_handle,
        consent_url=initiation.consent_url,
        provider=conn.provider,
        status=consent.status,
        valid_until=valid_until,
    )


@router.post("/webhook/{provider}")
async def receive_aa_webhook(
    provider: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> Dict[str, object]:
    """Receive and cryptographically verify Account Aggregator consent callbacks."""
    client_ip = get_client_ip(request)
    _enforce_rate_limit(_webhook_hits, f"{provider}:{client_ip}", _WEBHOOK_MAX)

    raw_body = await request.body()
    adapter = get_aa_adapter(provider)
    if not adapter.verify_webhook_signature(request.headers, raw_body):
        logger.warning("Rejected unverified AA webhook for provider=%s", sanitize_log_text(provider))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or unverified provider webhook signature.",
        )

    try:
        parsed = AAWebhookPayload(**json.loads(raw_body.decode("utf-8")))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Malformed webhook payload.",
        ) from exc

    now = datetime.now(timezone.utc)
    if parsed.timestamp is not None:
        ts = parsed.timestamp if parsed.timestamp.tzinfo else parsed.timestamp.replace(tzinfo=timezone.utc)
        if abs((now - ts).total_seconds()) > _REPLAY_MAX_AGE_SEC:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Webhook timestamp outside acceptable replay window.",
            )

    if parsed.event_id:
        event_key = f"{provider}:{parsed.event_id}"
        if event_key in _seen_webhook_events:
            return {"status": "already_processed", "idempotent": True}

    consent = db.scalar(
        select(AAConsent).where(AAConsent.consent_handle == parsed.consent_handle)
    )
    if consent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Consent handle not found.",
        )

    # Prevent re-activating a permanently revoked or expired consent
    if consent.status in ("revoked", "expired") and parsed.status == "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot re-activate a revoked or expired consent.",
        )

    conn = db.get(BankConnection, consent.connection_id)
    assert conn is not None

    if parsed.session_token:
        validate_encryption_ready(required=True)
        consent.encrypted_token_blob = encrypt_secret(parsed.session_token)

    consent.status = parsed.status
    if parsed.consent_id:
        consent.consent_id = parsed.consent_id
    if parsed.status == "revoked":
        consent.revoked_at = now
        consent.encrypted_token_blob = None
        conn.status = "revoked"
    elif parsed.status == "expired":
        conn.status = "expired"
    elif parsed.status == "rejected":
        conn.status = "disconnected"
    elif parsed.status == "active":
        conn.status = "active"
        if conn.next_sync_at is None:
            conn.next_sync_at = compute_next_sync_ist(now)

    db.add(
        SyncAuditLog(
            user_id=conn.user_id,
            connection_id=conn.id,
            trigger_type="webhook",
            status="succeeded" if parsed.status == "active" else "failed",
            error_summary=None if parsed.status == "active" else f"Consent {parsed.status}",
        )
    )
    db.commit()

    if parsed.event_id:
        if len(_seen_webhook_events) >= _MAX_SEEN_EVENTS:
            _seen_webhook_events.clear()
        _seen_webhook_events.add(f"{provider}:{parsed.event_id}")

    return {"status": "processed", "consent_status": consent.status}


@router.post("/{connection_id}/sync", response_model=BankConnectionActionResponse)
def sync_bank_connection(
    connection_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> BankConnectionActionResponse:
    """Manually synchronize transactions for an active, non-paused, non-expired bank connection."""
    _enforce_rate_limit(_user_hits, str(current_user.id), _USER_ACTION_MAX)
    conn = db.get(BankConnection, connection_id)
    ensure_resource_owner(conn, current_user)
    assert conn is not None

    res = sync_bank_connection_records(
        db, conn, trigger_type="manual", adapter=get_aa_adapter(conn.provider)
    )
    db.refresh(conn)
    consent = _latest_consent(db, conn.id)

    if res["status"] == "provider_not_configured":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=res["message"],
        )
    if res["status"] == "skipped":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=res["message"],
        )
    if res["status"] in ("paused", "failed"):
        err_cat = res.get("error_category")
        code = (
            status.HTTP_502_BAD_GATEWAY
            if err_cat in ("network_error", "provider_error")
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=code, detail=res["message"])

    return BankConnectionActionResponse(
        connection_id=conn.id,
        status=conn.status,
        consent_status=consent.status if consent else None,
        message=res["message"],
    )


@router.post("/{connection_id}/pause", response_model=BankConnectionActionResponse)
def pause_bank_sync(
    connection_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> BankConnectionActionResponse:
    """Pause automatic and manual synchronization for a bank connection."""
    _enforce_rate_limit(_user_hits, str(current_user.id), _USER_ACTION_MAX)
    conn = db.get(BankConnection, connection_id)
    ensure_resource_owner(conn, current_user)
    assert conn is not None

    conn.is_sync_paused = True
    conn.last_sync_status = "paused"
    db.add(
        SyncAuditLog(
            user_id=current_user.id,
            connection_id=conn.id,
            trigger_type="manual",
            status="succeeded",
            error_category="sync_paused",
            error_summary="Synchronization paused by user.",
        )
    )
    db.commit()
    consent = _latest_consent(db, conn.id)
    return BankConnectionActionResponse(
        connection_id=conn.id,
        status=conn.status,
        consent_status=consent.status if consent else None,
        message="Bank synchronization paused.",
    )


@router.post("/{connection_id}/resume", response_model=BankConnectionActionResponse)
def resume_bank_sync(
    connection_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> BankConnectionActionResponse:
    """Resume synchronization for an active, non-revoked, non-expired bank connection."""
    _enforce_rate_limit(_user_hits, str(current_user.id), _USER_ACTION_MAX)
    conn = db.get(BankConnection, connection_id)
    ensure_resource_owner(conn, current_user)
    assert conn is not None

    consent = _latest_consent(db, conn.id)
    now = datetime.now(timezone.utc)
    if consent is None or consent.status in ("revoked", "expired") or conn.status == "revoked":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot resume sync for a revoked or expired consent.",
        )
    if consent.valid_until is not None:
        vu = consent.valid_until if consent.valid_until.tzinfo else consent.valid_until.replace(tzinfo=timezone.utc)
        if vu <= now:
            consent.status = "expired"
            conn.status = "expired"
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot resume sync because consent has expired.",
            )

    conn.is_sync_paused = False
    conn.next_sync_at = compute_next_sync_ist(now)
    conn.last_sync_status = "active"
    db.add(
        SyncAuditLog(
            user_id=current_user.id,
            connection_id=conn.id,
            trigger_type="manual",
            status="succeeded",
            error_summary="Synchronization resumed by user.",
        )
    )
    db.commit()
    return BankConnectionActionResponse(
        connection_id=conn.id,
        status=conn.status,
        consent_status=consent.status,
        message="Bank synchronization resumed.",
    )


@router.post("/{connection_id}/revoke", response_model=BankConnectionActionResponse)
def revoke_bank_connection(
    connection_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> BankConnectionActionResponse:
    """Revoke consent, clear encrypted tokens, and disconnect the bank link."""
    _enforce_rate_limit(_user_hits, str(current_user.id), _USER_ACTION_MAX)
    conn = db.get(BankConnection, connection_id)
    ensure_resource_owner(conn, current_user)
    assert conn is not None

    consent = _latest_consent(db, conn.id)
    now = datetime.now(timezone.utc)
    if consent is not None and consent.consent_id:
        adapter = get_aa_adapter(conn.provider)
        try:
            adapter.revoke_consent(consent.consent_id)
        except ProviderNotConfiguredError:
            pass

    if consent is not None:
        consent.status = "revoked"
        consent.revoked_at = now
        consent.encrypted_token_blob = None

    conn.status = "revoked"
    db.add(
        SyncAuditLog(
            user_id=current_user.id,
            connection_id=conn.id,
            trigger_type="manual",
            status="succeeded",
            error_summary="Consent revoked by user",
        )
    )
    db.commit()
    return BankConnectionActionResponse(
        connection_id=conn.id,
        status=conn.status,
        consent_status="revoked",
        message="Consent revoked and bank connection disconnected.",
    )


@router.get("/{connection_id}/audit", response_model=List[SyncAuditLogResponse])
def get_bank_connection_audit(
    connection_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> List[SyncAuditLogResponse]:
    """Return sanitized sync and consent audit history for a user-owned bank connection."""
    conn = db.get(BankConnection, connection_id)
    ensure_resource_owner(conn, current_user)
    assert conn is not None

    rows = list(
        db.scalars(
            select(SyncAuditLog)
            .where(
                SyncAuditLog.connection_id == conn.id,
                SyncAuditLog.user_id == current_user.id,
            )
            .order_by(SyncAuditLog.created_at.desc())
            .limit(50)
        ).all()
    )
    return [SyncAuditLogResponse.model_validate(r) for r in rows]
