"""JWT authentication endpoints (register, login, logout, profile)."""

from datetime import datetime, timezone
from typing import Annotated, Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_token_payload
from app.core.config import get_settings
from app.core.rate_limit import enforce_rate_limit, get_client_ip
from app.core.security import create_access_token, get_password_hash, verify_password
from app.db.session import get_db
from app.models.revoked_token import RevokedToken
from app.models.user import User
from app.schemas.auth import (
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
)
def register_user(
    request: Request,
    payload: UserRegisterRequest,
    db: Annotated[Session, Depends(get_db)],
) -> TokenResponse:
    """Create a new user account and issue an initial JWT."""
    settings = get_settings()
    client_ip = get_client_ip(request)
    normalized_email = payload.email.lower().strip()
    enforce_rate_limit(
        "auth_register",
        client_ip,
        max_requests=settings.AUTH_REGISTER_IP_LIMIT,
        window_seconds=60,
    )
    enforce_rate_limit(
        "auth_register_email",
        normalized_email,
        max_requests=5,
        window_seconds=60,
    )
    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=normalized_email,
        full_name=payload.full_name.strip(),
        hashed_password=get_password_hash(payload.password),
        default_currency=payload.default_currency.upper(),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(subject=str(user.id))
    return TokenResponse(
        access_token=token,
        user=UserResponse.model_validate(user),
    )


@router.post("/login", response_model=TokenResponse)
def login_user(
    request: Request,
    payload: UserLoginRequest,
    db: Annotated[Session, Depends(get_db)],
) -> TokenResponse:
    """Authenticate an existing user and return a JWT."""
    settings = get_settings()
    client_ip = get_client_ip(request)
    normalized_email = payload.email.lower().strip()
    enforce_rate_limit(
        "auth_login",
        f"{client_ip}:{normalized_email}",
        max_requests=settings.AUTH_LOGIN_ACCOUNT_LIMIT,
        window_seconds=60,
    )
    enforce_rate_limit(
        "auth_login_ip",
        client_ip,
        max_requests=settings.AUTH_LOGIN_IP_LIMIT,
        window_seconds=60,
    )
    user = db.scalar(select(User).where(User.email == normalized_email))
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive.",
        )

    token = create_access_token(subject=str(user.id))
    return TokenResponse(
        access_token=token,
        user=UserResponse.model_validate(user),
    )


@router.post("/logout", status_code=status.HTTP_200_OK)
def logout_user(
    current_user: Annotated[User, Depends(get_current_user)],
    payload: Annotated[Dict[str, Any], Depends(get_token_payload)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Revoke the active JWT so it can no longer be used."""
    jti = str(payload["jti"])
    exp_timestamp = payload.get("exp")
    expires_at = (
        datetime.fromtimestamp(exp_timestamp, tz=timezone.utc)
        if isinstance(exp_timestamp, (int, float))
        else datetime.now(timezone.utc)
    )

    existing = db.scalar(select(RevokedToken).where(RevokedToken.jti == jti))
    if existing is None:
        db.add(
            RevokedToken(
                jti=jti,
                user_id=current_user.id,
                expires_at=expires_at,
            )
        )
        db.commit()

    return {"detail": "Successfully logged out."}


@router.get("/me", response_model=UserResponse)
def get_me(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserResponse:
    """Return the authenticated user's profile."""
    return UserResponse.model_validate(current_user)
