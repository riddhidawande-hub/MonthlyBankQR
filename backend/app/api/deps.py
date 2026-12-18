"""Reusable FastAPI dependencies for authentication, revocation, and ownership checks."""

import uuid
from typing import Annotated, Any, Dict, Protocol

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.revoked_token import RevokedToken
from app.models.user import User

settings = get_settings()
oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_PREFIX}/auth/login"
)


class OwnedResource(Protocol):
    """Protocol for any ORM model with a user_id owner field."""

    user_id: uuid.UUID


def get_token_payload(
    token: Annotated[str, Depends(oauth2_scheme)],
) -> Dict[str, Any]:
    """Decode and validate Bearer JWT payload."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate authentication credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(token)
        if not payload.get("sub") or not payload.get("jti"):
            raise credentials_exception
        return payload
    except (jwt.PyJWTError, ValueError, RuntimeError):
        raise credentials_exception


def get_current_user(
    payload: Annotated[Dict[str, Any], Depends(get_token_payload)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """Resolve and validate the authenticated, non-revoked user."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate authentication credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        user_id = uuid.UUID(str(payload["sub"]))
        jti = str(payload["jti"])
    except (KeyError, ValueError):
        raise credentials_exception

    revoked = db.scalar(select(RevokedToken).where(RevokedToken.jti == jti))
    if revoked is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise credentials_exception
    return user


def ensure_resource_owner(resource: OwnedResource | None, current_user: User) -> None:
    """Verify resource exists and belongs to current_user, preventing IDOR."""
    if resource is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Resource not found.",
        )
    if resource.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this resource.",
        )
