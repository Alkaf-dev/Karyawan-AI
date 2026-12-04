from __future__ import annotations

from datetime import datetime, timezone

import jwt
from fastapi import APIRouter
from sqlalchemy import select

from app.core.deps import CurrentUser, DB
from app.core.config import settings
from app.core.errors import AuthenticationError, ConflictError, PermissionDeniedError, ValidationError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.schemas.common import (
    LoginRequest,
    PasswordChange,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
    UserOut,
)
from app.services.audit import record_audit
from app.services.billing import BillingService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenPair)
def login(payload: LoginRequest, db: DB):
    email = payload.email.lower()
    user = db.scalar(select(User).where(User.email == email))
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise AuthenticationError("Invalid email or password")
    user.last_login_at = datetime.now(timezone.utc)
    db.add(user)
    record_audit(db, action="auth.login", user_id=user.id)
    db.commit()
    return TokenPair(
        access_token=create_access_token(str(user.id)),
        refresh_token=create_refresh_token(str(user.id)),
    )


@router.post("/register", response_model=TokenPair, status_code=201)
def register(payload: RegisterRequest, db: DB):
    """Self-service signup. New accounts own only what they create and start on a trial."""
    if not settings.public_signup_enabled:
        raise PermissionDeniedError("Public sign-up is disabled on this server")
    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise ConflictError("An account with this email already exists")
    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        is_active=True,
        is_superuser=False,
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.flush()
    record_audit(db, action="auth.registered", user_id=user.id, entity_type="user", entity_id=str(user.id))
    db.commit()
    db.refresh(user)
    BillingService(db).start_trial(user)
    return TokenPair(
        access_token=create_access_token(str(user.id)),
        refresh_token=create_refresh_token(str(user.id)),
    )


@router.get("/config")
def auth_config():
    return {"signup_enabled": settings.public_signup_enabled, "trial_days": settings.trial_days}


@router.post("/refresh", response_model=TokenPair)
def refresh(payload: RefreshRequest, db: DB):
    try:
        data = decode_token(payload.refresh_token, expected_type="refresh")
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Refresh token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid refresh token") from exc
    user = db.get(User, data.get("sub"))
    if not user or not user.is_active:
        raise AuthenticationError("User inactive or missing")
    return TokenPair(
        access_token=create_access_token(str(user.id)),
        refresh_token=create_refresh_token(str(user.id)),
    )


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser):
    return user


@router.post("/change-password")
def change_password(payload: PasswordChange, user: CurrentUser, db: DB):
    if not verify_password(payload.current_password, user.password_hash):
        raise ValidationError("Current password is incorrect")
    user.password_hash = hash_password(payload.new_password)
    db.add(user)
    record_audit(db, action="auth.password_changed", user_id=user.id)
    db.commit()
    return {"message": "Password updated"}
