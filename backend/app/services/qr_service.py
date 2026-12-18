"""Cryptographically secure QR token generation, PNG rendering, and PDF integrity verification."""

from datetime import datetime, timezone
import hashlib
import hmac
from pathlib import Path
import secrets
from typing import Any, Dict, Optional, Tuple
import uuid

import qrcode
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.qr_token import QRToken
from app.models.report import Report


def generate_token_pair() -> Tuple[str, str]:
    """Generate a cryptographically random token and its SHA-256 hex digest."""
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    return raw_token, token_hash


def compute_file_sha256(file_path: Path) -> str:
    """Compute SHA-256 hex checksum of a file on disk."""
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_verification_url(raw_token: str) -> Tuple[str, bool]:
    """Build verification URL using APP_BASE_URL, blocking localhost/HTTP in production."""
    settings = get_settings()
    base_url = settings.APP_BASE_URL.strip().rstrip("/")
    is_prod = settings.APP_ENV.lower() == "production"
    is_localhost = "localhost" in base_url.lower() or "127.0.0.1" in base_url

    if is_prod:
        if not base_url.startswith("https://") or is_localhost:
            raise ValueError(
                "Production QR codes require a non-localhost HTTPS APP_BASE_URL."
            )
        return f"{base_url}/verify/{raw_token}", False

    is_dev_only = is_localhost or not base_url.startswith("https://")
    return f"{base_url}/verify/{raw_token}", is_dev_only


def render_qr_png(verify_url: str, output_path: Path) -> Path:
    """Generate a crisp high-contrast PNG QR code containing only the verification URL."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(verify_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0a192f", back_color="white")
    img.save(str(output_path))
    return output_path


def create_qr_for_finalized_report(
    db: Session,
    user_id: uuid.UUID,
    report: Report,
    token_hash: str,
    qr_image_path: Path,
    is_dev_only: bool,
) -> QRToken:
    """Persist a QRToken record for a finalized report (stores only token hash)."""
    qr_record = QRToken(
        user_id=user_id,
        report_id=report.id,
        report_month=report.report_month,
        report_version=report.version,
        token_hash=token_hash,
        token_reference=token_hash,
        qr_image_path=str(qr_image_path),
        is_development_only=is_dev_only,
        status="active",
        purpose_note=f"Report {report.report_month} v{report.version} verification",
    )
    db.add(qr_record)
    db.commit()
    db.refresh(qr_record)
    return qr_record


def issue_new_qr_for_existing_report(
    db: Session,
    user_id: uuid.UUID,
    report: Report,
    force_regenerate: bool = False,
) -> Tuple[QRToken, str]:
    """Issue or regenerate a QR token for an existing finalized report."""
    active_existing = list(
        db.scalars(
            select(QRToken).where(
                QRToken.user_id == user_id,
                QRToken.report_id == report.id,
                QRToken.status == "active",
            )
        ).all()
    )

    if active_existing and not force_regenerate:
        raise FileExistsError(
            f"An active QR code already exists for report {report.report_month} v{report.version}."
        )

    now = datetime.now(timezone.utc)
    for old in active_existing:
        old.status = "revoked"
        old.revoked_at = now

    raw_token, token_hash = generate_token_pair()
    verify_url, is_dev_only = build_verification_url(raw_token)

    settings = get_settings()
    qr_dir = Path(settings.QR_DIR).resolve() / str(user_id)
    qr_path = qr_dir / f"qr_{report.report_month}_v{report.version}_{uuid.uuid4().hex[:8]}.png"
    render_qr_png(verify_url, qr_path)

    qr_record = create_qr_for_finalized_report(
        db=db,
        user_id=user_id,
        report=report,
        token_hash=token_hash,
        qr_image_path=qr_path,
        is_dev_only=is_dev_only,
    )
    return qr_record, verify_url


def revoke_qr_token(db: Session, qr_record: QRToken) -> QRToken:
    """Revoke an active QR token so it can no longer verify."""
    qr_record.status = "revoked"
    qr_record.revoked_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(qr_record)
    return qr_record


def verify_public_qr_token(db: Session, raw_token: str) -> Dict[str, Any]:
    """Verify a public QR token and check PDF SHA-256 integrity without exposing private data."""
    now = datetime.now(timezone.utc)
    if not raw_token or len(raw_token) < 16 or len(raw_token) > 128:
        return {
            "status": "invalid",
            "report_month": None,
            "report_type": None,
            "report_version": None,
            "integrity_passed": False,
            "verified_at": now,
            "is_development_only": None,
            "message": "Invalid or unrecognized verification token.",
        }

    candidate_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    qr_record = db.scalar(select(QRToken).where(QRToken.token_hash == candidate_hash))

    if qr_record is None or not hmac.compare_digest(
        qr_record.token_hash or "", candidate_hash
    ):
        return {
            "status": "invalid",
            "report_month": None,
            "report_type": None,
            "report_version": None,
            "integrity_passed": False,
            "verified_at": now,
            "is_development_only": None,
            "message": "Invalid or unrecognized verification token.",
        }

    if qr_record.status == "revoked":
        return {
            "status": "revoked",
            "report_month": qr_record.report_month,
            "report_type": "Monthly Financial Report",
            "report_version": qr_record.report_version,
            "integrity_passed": False,
            "verified_at": now,
            "is_development_only": qr_record.is_development_only,
            "message": "This verification QR code has been revoked.",
        }

    report: Optional[Report] = (
        db.get(Report, qr_record.report_id) if qr_record.report_id else None
    )
    if (
        report is None
        or report.status != "generated"
        or not report.file_path
        or not report.pdf_sha256
    ):
        return {
            "status": "invalid",
            "report_month": qr_record.report_month,
            "report_type": "Monthly Financial Report",
            "report_version": qr_record.report_version,
            "integrity_passed": False,
            "verified_at": now,
            "is_development_only": qr_record.is_development_only,
            "message": "Associated report could not be verified.",
        }

    settings = get_settings()
    report_root = (Path(settings.REPORT_DIR).resolve() / str(report.user_id)).resolve()
    pdf_path = Path(report.file_path).resolve()

    if not pdf_path.is_relative_to(report_root) or not pdf_path.exists():
        return {
            "status": "invalid",
            "report_month": report.report_month,
            "report_type": "Monthly Financial Report",
            "report_version": report.version,
            "integrity_passed": False,
            "verified_at": now,
            "is_development_only": qr_record.is_development_only,
            "message": "Report document is missing or failed integrity verification.",
        }

    actual_sha256 = compute_file_sha256(pdf_path)
    if not hmac.compare_digest(actual_sha256, report.pdf_sha256):
        return {
            "status": "invalid",
            "report_month": report.report_month,
            "report_type": "Monthly Financial Report",
            "report_version": report.version,
            "integrity_passed": False,
            "verified_at": now,
            "is_development_only": qr_record.is_development_only,
            "message": "Report integrity check failed (document checksum mismatch).",
        }

    qr_record.last_verified_at = now
    db.commit()

    return {
        "status": "valid",
        "report_month": report.report_month,
        "report_type": "Monthly Financial Report",
        "report_version": report.version,
        "integrity_passed": True,
        "verified_at": now,
        "is_development_only": qr_record.is_development_only,
        "message": "Report is authentic and passed SHA-256 integrity verification.",
    }
