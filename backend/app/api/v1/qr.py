"""Protected QR management endpoints and rate-limited public QR verification."""

from pathlib import Path
from typing import Annotated, List
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ensure_resource_owner, get_current_user
from app.core.config import get_settings
from app.core.rate_limit import ScopedRateLimitShim, enforce_rate_limit, get_client_ip
from app.db.session import get_db
from app.models.qr_token import QRToken
from app.models.report import Report
from app.models.user import User
from app.schemas.qr import (
    PublicQRVerifyResponse,
    QRGenerateRequest,
    QRTokenResponse,
)
from app.services.qr_service import (
    issue_new_qr_for_existing_report,
    revoke_qr_token,
    verify_public_qr_token,
)

router = APIRouter(prefix="/qr", tags=["QR Verification"])

# Shared Redis-backed sliding-window rate limiter for public verification (prevents enumeration)
_VERIFY_RATE_WINDOW_SEC = 60
_VERIFY_RATE_MAX_REQUESTS = 30
_verify_hits = ScopedRateLimitShim("qr_verify")


def _enforce_verify_rate_limit(request: Request) -> None:
    enforce_rate_limit(
        "qr_verify",
        get_client_ip(request),
        max_requests=_VERIFY_RATE_MAX_REQUESTS,
        window_seconds=_VERIFY_RATE_WINDOW_SEC,
    )


@router.get("/verify/{token}", response_model=PublicQRVerifyResponse)
def public_verify_qr(
    token: str,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> PublicQRVerifyResponse:
    """Publicly verify a report QR token and its SHA-256 PDF integrity."""
    _enforce_verify_rate_limit(request)
    res = verify_public_qr_token(db, token)
    return PublicQRVerifyResponse(**res)


@router.post(
    "/generate",
    response_model=QRTokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def generate_qr(
    payload: QRGenerateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> QRTokenResponse:
    """Generate a unique QR code for a finalized user-owned report."""
    report = db.get(Report, payload.report_id)
    ensure_resource_owner(report, current_user)
    assert report is not None

    if report.status != "generated" or not report.pdf_sha256:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="QR codes can only be generated for finalized PDF reports.",
        )

    try:
        qr_record, verify_url = issue_new_qr_for_existing_report(
            db, current_user.id, report, force_regenerate=False
        )
    except FileExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    resp = QRTokenResponse.model_validate(qr_record)
    resp.verification_url = verify_url
    return resp


@router.get("", response_model=List[QRTokenResponse])
def list_qr_tokens(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> List[QRTokenResponse]:
    """List QR verification records owned by the authenticated user."""
    rows = db.scalars(
        select(QRToken)
        .where(
            QRToken.user_id == current_user.id,
            QRToken.report_id.is_not(None),
        )
        .order_by(QRToken.created_at.desc())
    ).all()
    return [QRTokenResponse.model_validate(r) for r in rows]


@router.get("/{qr_id}", response_model=QRTokenResponse)
def get_qr_details(
    qr_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> QRTokenResponse:
    """Retrieve details for an owned QR verification record."""
    qr_record = db.get(QRToken, qr_id)
    ensure_resource_owner(qr_record, current_user)
    return QRTokenResponse.model_validate(qr_record)


@router.get("/{qr_id}/image")
def download_qr_image(
    qr_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> FileResponse:
    """Securely stream the QR PNG image after ownership and path validation."""
    qr_record = db.get(QRToken, qr_id)
    ensure_resource_owner(qr_record, current_user)
    assert qr_record is not None

    if not qr_record.qr_image_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="QR image is not available.",
        )

    settings = get_settings()
    qr_root = (Path(settings.QR_DIR).resolve() / str(current_user.id)).resolve()
    resolved_img = Path(qr_record.qr_image_path).resolve()

    if not resolved_img.is_relative_to(qr_root) or not resolved_img.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="QR image file not found.",
        )

    filename = f"MonthlyBankQR_{qr_record.report_month or 'report'}_v{qr_record.report_version or 1}_qr.png"
    return FileResponse(
        path=str(resolved_img),
        media_type="image/png",
        filename=filename,
    )


@router.post("/{qr_id}/revoke", response_model=QRTokenResponse)
def revoke_qr(
    qr_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> QRTokenResponse:
    """Revoke an owned QR token so it can no longer verify."""
    qr_record = db.get(QRToken, qr_id)
    ensure_resource_owner(qr_record, current_user)
    assert qr_record is not None

    updated = revoke_qr_token(db, qr_record)
    return QRTokenResponse.model_validate(updated)


@router.post("/{qr_id}/regenerate", response_model=QRTokenResponse)
def regenerate_qr(
    qr_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> QRTokenResponse:
    """Revoke an existing QR and issue a fresh verification QR for the same report."""
    qr_record = db.get(QRToken, qr_id)
    ensure_resource_owner(qr_record, current_user)
    assert qr_record is not None

    if not qr_record.report_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="QR record is not linked to a monthly report.",
        )
    report = db.get(Report, qr_record.report_id)
    ensure_resource_owner(report, current_user)
    assert report is not None

    try:
        new_qr, verify_url = issue_new_qr_for_existing_report(
            db, current_user.id, report, force_regenerate=True
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )
    resp = QRTokenResponse.model_validate(new_qr)
    resp.verification_url = verify_url
    return resp
