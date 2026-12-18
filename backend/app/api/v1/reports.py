"""Protected Stage 8 monthly PDF report endpoints."""

from pathlib import Path
from typing import Annotated, List
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ensure_resource_owner, get_current_user
from app.core.config import get_settings
from app.core.rate_limit import enforce_rate_limit
from app.db.session import get_db
from app.models.report import Report
from app.models.user import User
from app.schemas.report import (
    ReportGenerateRequest,
    ReportResponse,
    ReportStatusResponse,
)
from app.services.pdf_report_service import generate_monthly_pdf_report

router = APIRouter(prefix="/reports", tags=["Monthly Reports"])


@router.post(
    "/generate",
    response_model=ReportResponse,
    status_code=status.HTTP_201_CREATED,
)
def generate_report(
    payload: ReportGenerateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ReportResponse:
    """Generate a new versioned monthly PDF financial report."""
    enforce_rate_limit(
        "report_generate",
        str(current_user.id),
        max_requests=15,
        window_seconds=60,
    )
    report = generate_monthly_pdf_report(db, current_user, payload.month)
    return ReportResponse.model_validate(report)


@router.get("", response_model=List[ReportResponse])
def list_reports(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> List[ReportResponse]:
    """List all monthly reports owned by the authenticated user."""
    rows = db.scalars(
        select(Report)
        .where(Report.user_id == current_user.id)
        .order_by(Report.report_month.desc(), Report.version.desc())
    ).all()
    return [ReportResponse.model_validate(r) for r in rows]


@router.get("/{report_id}", response_model=ReportResponse)
def get_report_details(
    report_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ReportResponse:
    """Get details for a specific report after verifying ownership."""
    report = db.get(Report, report_id)
    ensure_resource_owner(report, current_user)
    return ReportResponse.model_validate(report)


@router.get("/{report_id}/status", response_model=ReportStatusResponse)
def get_report_status(
    report_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ReportStatusResponse:
    """Get generation status for a user-owned report."""
    report = db.get(Report, report_id)
    ensure_resource_owner(report, current_user)
    return ReportStatusResponse.model_validate(report)


@router.post(
    "/{report_id}/regenerate",
    response_model=ReportResponse,
    status_code=status.HTTP_201_CREATED,
)
def regenerate_report(
    report_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ReportResponse:
    """Create a new versioned PDF report for the same period, preserving prior versions."""
    enforce_rate_limit(
        "report_generate",
        str(current_user.id),
        max_requests=15,
        window_seconds=60,
    )
    existing = db.get(Report, report_id)
    ensure_resource_owner(existing, current_user)
    assert existing is not None
    new_report = generate_monthly_pdf_report(db, current_user, existing.report_month)
    return ReportResponse.model_validate(new_report)


@router.get("/{report_id}/download")
def download_report_pdf(
    report_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> FileResponse:
    """Securely stream the PDF file after verifying ownership and path boundaries."""
    report = db.get(Report, report_id)
    ensure_resource_owner(report, current_user)
    assert report is not None

    if report.status != "generated" or not report.file_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Generated PDF file is not available for this report.",
        )

    settings = get_settings()
    user_root = (Path(settings.REPORT_DIR).resolve() / str(current_user.id)).resolve()
    resolved_file = Path(report.file_path).resolve()

    if not resolved_file.is_relative_to(user_root) or not resolved_file.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Report file not found.",
        )

    download_name = f"MonthlyBankQR_{report.report_month}_v{report.version}.pdf"
    return FileResponse(
        path=str(resolved_file),
        media_type="application/pdf",
        filename=download_name,
    )
