from __future__ import annotations

import base64
import hashlib
import secrets
from urllib.parse import urlencode

import httpx

from app.core.config import settings
from app.core.errors import ExternalServiceError
from app.integrations.base import OAuthPlatform, OAuthTokens

SCOPES = ["tweet.read", "tweet.write", "users.read", "offline.access"]


def generate_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:128]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


class XAdapter(OAuthPlatform):
    key = "x"
    display_name = "X"
    required_settings = ("x_client_id", "x_client_secret")

    def _basic_auth(self) -> str:
        raw = f"{settings.x_client_id}:{settings.x_client_secret}".encode()
        return base64.b64encode(raw).decode()

    def authorize_url(self, state: str, code_challenge: str) -> str:
        self.require_configured()
        params = {
            "response_type": "code",
            "client_id": settings.x_client_id,
            "redirect_uri": settings.x_redirect_uri,
            "scope": " ".join(SCOPES),
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        return "https://x.com/i/oauth2/authorize?" + urlencode(params)

    def exchange_code(self, code: str, code_verifier: str = "") -> OAuthTokens:
        self.require_configured()
        with httpx.Client(timeout=60) as client:
            response = client.post(
                "https://api.x.com/2/oauth2/token",
                headers={
                    "Authorization": f"Basic {self._basic_auth()}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data={
                    "code": code,
                    "grant_type": "authorization_code",
                    "redirect_uri": settings.x_redirect_uri,
                    "code_verifier": code_verifier,
                },
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"X OAuth error: {response.text[:400]}")
        data = response.json()
        return OAuthTokens(
            access_token=data["access_token"],
            refresh_token=data.get("refresh_token", ""),
            expires_in=data.get("expires_in"),
        )

    def refresh(self, refresh_token: str) -> OAuthTokens:
        self.require_configured()
        with httpx.Client(timeout=60) as client:
            response = client.post(
                "https://api.x.com/2/oauth2/token",
                headers={
                    "Authorization": f"Basic {self._basic_auth()}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data={"grant_type": "refresh_token", "refresh_token": refresh_token},
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"X refresh error: {response.text[:400]}")
        data = response.json()
        return OAuthTokens(
            access_token=data["access_token"],
            refresh_token=data.get("refresh_token", refresh_token),
            expires_in=data.get("expires_in"),
        )

    def fetch_user(self, access_token: str) -> dict:
        with httpx.Client(timeout=60) as client:
            response = client.get(
                "https://api.x.com/2/users/me",
                params={"user.fields": "public_metrics,description,profile_image_url"},
                headers={"Authorization": f"Bearer {access_token}"},
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"X user fetch failed: {response.text[:400]}")
        return response.json().get("data", {})

    def create_post(self, access_token: str, text: str) -> dict:
        with httpx.Client(timeout=60) as client:
            response = client.post(
                "https://api.x.com/2/tweets",
                headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
                json={"text": text[:280]},
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"X publish failed: {response.text[:400]}")
        return response.json().get("data", {})

    def post_metrics(self, access_token: str, post_id: str) -> dict:
        with httpx.Client(timeout=60) as client:
            response = client.get(
                f"https://api.x.com/2/tweets/{post_id}",
                params={"tweet.fields": "public_metrics,non_public_metrics"},
                headers={"Authorization": f"Bearer {access_token}"},
            )
        if response.status_code >= 400:
            return {"error": "metrics_unavailable", "detail": response.text[:300]}
        return response.json().get("data", {})
