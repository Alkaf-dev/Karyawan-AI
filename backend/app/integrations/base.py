from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

import jwt
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.crypto import token_cipher
from app.core.errors import IntegrationNotConfiguredError, PlatformCapabilityError
from app.models.social import SocialAccount, SocialAccountToken


@dataclass
class OAuthTokens:
    access_token: str
    refresh_token: str = ""
    expires_in: int | None = None
    refresh_expires_in: int | None = None
    scopes: list[str] | None = None


def create_oauth_state(platform: str, business_id: uuid.UUID, redirect_to: str = "") -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "type": "oauth_state",
            "platform": platform,
            "business_id": str(business_id),
            "redirect_to": redirect_to,
            "iat": now,
            "exp": now.timestamp() + 900,
        },
        settings.app_secret_key,
        algorithm="HS256",
    )


def verify_oauth_state(state: str) -> dict:
    try:
        payload = jwt.decode(state, settings.app_secret_key, algorithms=["HS256"])
    except jwt.InvalidTokenError as exc:
        raise IntegrationNotConfiguredError("OAuth state is invalid or expired") from exc
    if payload.get("type") != "oauth_state":
        raise IntegrationNotConfiguredError("OAuth state type mismatch")
    return payload


class OAuthPlatform:
    key: str = ""
    display_name: str = ""
    required_settings: tuple[str, ...] = ()

    def missing_configuration(self) -> list[str]:
        return [name for name in self.required_settings if not getattr(settings, name, "")]

    def is_configured(self) -> bool:
        return not self.missing_configuration()

    def require_configured(self) -> None:
        missing = self.missing_configuration()
        if missing:
            raise IntegrationNotConfiguredError(
                f"{self.display_name} integration is not configured. Missing: {', '.join(missing)}.",
                details={"platform": self.key, "status": "awaiting_credentials", "missing": missing},
            )

    def authorize_url(self, state: str) -> str:  # pragma: no cover - overridden
        raise PlatformCapabilityError("OAuth not implemented for this platform")

    def exchange_code(self, code: str) -> OAuthTokens:  # pragma: no cover - overridden
        raise PlatformCapabilityError("OAuth not implemented for this platform")

    def refresh(self, refresh_token: str) -> OAuthTokens:  # pragma: no cover - overridden
        raise PlatformCapabilityError("Token refresh not implemented for this platform")


def store_account_tokens(
    db: Session,
    account: SocialAccount,
    tokens: OAuthTokens,
) -> SocialAccountToken:
    now = datetime.now(timezone.utc)
    expires_at = (
        datetime.fromtimestamp(now.timestamp() + tokens.expires_in, tz=timezone.utc)
        if tokens.expires_in
        else None
    )
    refresh_expires_at = (
        datetime.fromtimestamp(now.timestamp() + tokens.refresh_expires_in, tz=timezone.utc)
        if tokens.refresh_expires_in
        else None
    )
    record = (
        db.query(SocialAccountToken)
        .filter(SocialAccountToken.social_account_id == account.id)
        .one_or_none()
    )
    if record is None:
        record = SocialAccountToken(social_account_id=account.id)
        db.add(record)
    record.access_token_encrypted = token_cipher.encrypt(tokens.access_token)
    record.refresh_token_encrypted = token_cipher.encrypt(tokens.refresh_token)
    record.token_expires_at = expires_at
    record.refresh_expires_at = refresh_expires_at
    account.token_expires_at = expires_at
    if tokens.scopes:
        account.scopes = tokens.scopes
    db.add(account)
    db.flush()
    return record


def get_access_token(db: Session, account: SocialAccount) -> str:
    record = (
        db.query(SocialAccountToken)
        .filter(SocialAccountToken.social_account_id == account.id)
        .one_or_none()
    )
    if not record or not record.access_token_encrypted:
        raise IntegrationNotConfiguredError(
            f"Account '{account.account_name}' has no stored access token. Reconnect the account.",
            details={"status": "awaiting_credentials"},
        )
    return token_cipher.decrypt(record.access_token_encrypted)


def get_refresh_token(db: Session, account: SocialAccount) -> str:
    record = (
        db.query(SocialAccountToken)
        .filter(SocialAccountToken.social_account_id == account.id)
        .one_or_none()
    )
    if not record or not record.refresh_token_encrypted:
        return ""
    return token_cipher.decrypt(record.refresh_token_encrypted)
