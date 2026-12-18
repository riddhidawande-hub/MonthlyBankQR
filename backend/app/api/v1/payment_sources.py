"""User-isolated PaymentSource CRUD endpoints."""

import uuid
from typing import Annotated, List

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ensure_resource_owner, get_current_user
from app.db.session import get_db
from app.models.payment_source import PaymentSource
from app.models.user import User
from app.schemas.payment_source import PaymentSourceCreate, PaymentSourceResponse

router = APIRouter(prefix="/payment-sources", tags=["Payment Sources"])


@router.get("", response_model=List[PaymentSourceResponse])
def list_payment_sources(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> List[PaymentSourceResponse]:
    """List only payment sources belonging to the authenticated user."""
    sources = db.scalars(
        select(PaymentSource)
        .where(PaymentSource.user_id == current_user.id)
        .order_by(PaymentSource.created_at.desc())
    ).all()
    return [PaymentSourceResponse.model_validate(item) for item in sources]


@router.post(
    "",
    response_model=PaymentSourceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_payment_source(
    payload: PaymentSourceCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PaymentSourceResponse:
    """Create a payment source scoped strictly to the authenticated user."""
    source = PaymentSource(
        user_id=current_user.id,
        source_name=payload.source_name.strip(),
        source_type=payload.source_type,
        institution_name=(
            payload.institution_name.strip() if payload.institution_name else None
        ),
        masked_identifier=(
            payload.masked_identifier.strip() if payload.masked_identifier else None
        ),
        currency=payload.currency.upper(),
    )
    db.add(source)
    db.commit()
    db.refresh(source)
    return PaymentSourceResponse.model_validate(source)


@router.get("/{source_id}", response_model=PaymentSourceResponse)
def get_payment_source(
    source_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> PaymentSourceResponse:
    """Retrieve a single payment source after verifying user ownership."""
    source = db.get(PaymentSource, source_id)
    ensure_resource_owner(source, current_user)
    return PaymentSourceResponse.model_validate(source)


@router.delete("/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_payment_source(
    source_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    """Delete a payment source after verifying user ownership."""
    source = db.get(PaymentSource, source_id)
    ensure_resource_owner(source, current_user)
    db.delete(source)
    db.commit()
