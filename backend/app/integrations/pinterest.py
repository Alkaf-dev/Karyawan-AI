from __future__ import annotations

import base64
from urllib.parse import urlencode

import httpx

from app.core.config import settings
from app.core.errors import ExternalServiceError
from app.integrations.base import OAuthPlatform, OAuthTokens

SCOPES = ["boards:read", "boards:write", "pins:read", "pins:write", "user_accounts:read"]


class PinterestAdapter(OAuthPlatform):
    key = "pinterest"
    display_name = "Pinterest"
    required_settings = ("pinterest_client_id", "pinterest_client_secret")

    def _basic_auth(self) -> str:
        raw = f"{settings.pinterest_client_id}:{settings.pinterest_client_secret}".encode()
        return base64.b64encode(raw).decode()

    def authorize_url(self, state: str) -> str:
        self.require_configured()
        params = {
            "client_id": settings.pinterest_client_id,
            "redirect_uri": settings.pinterest_redirect_uri,
            "response_type": "code",
            "scope": ",".join(SCOPES),
            "state": state,
        }
        return "https://www.pinterest.com/oauth/?" + urlencode(params)

    def exchange_code(self, code: str) -> OAuthTokens:
        self.require_configured()
        with httpx.Client(timeout=60) as client:
            response = client.post(
                "https://api.pinterest.com/v5/oauth/token",
                headers={
                    "Authorization": f"Basic {self._basic_auth()}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": settings.pinterest_redirect_uri,
                },
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"Pinterest OAuth error: {response.text[:400]}")
        data = response.json()
        return OAuthTokens(
            access_token=data["access_token"],
            refresh_token=data.get("refresh_token", ""),
            expires_in=data.get("expires_in"),
            refresh_expires_in=data.get("refresh_token_expires_in"),
            scopes=(data.get("scope") or "").split(","),
        )

    def refresh(self, refresh_token: str) -> OAuthTokens:
        self.require_configured()
        with httpx.Client(timeout=60) as client:
            response = client.post(
                "https://api.pinterest.com/v5/oauth/token",
                headers={
                    "Authorization": f"Basic {self._basic_auth()}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data={"grant_type": "refresh_token", "refresh_token": refresh_token},
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"Pinterest refresh error: {response.text[:400]}")
        data = response.json()
        return OAuthTokens(
            access_token=data["access_token"],
            refresh_token=data.get("refresh_token", refresh_token),
            expires_in=data.get("expires_in"),
        )

    def fetch_user(self, access_token: str) -> dict:
        with httpx.Client(timeout=60) as client:
            response = client.get(
                "https://api.pinterest.com/v5/user_account",
                headers={"Authorization": f"Bearer {access_token}"},
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"Pinterest user fetch failed: {response.text[:400]}")
        return response.json()

    def list_boards(self, access_token: str) -> list[dict]:
        with httpx.Client(timeout=60) as client:
            response = client.get(
                "https://api.pinterest.com/v5/boards",
                params={"page_size": 100},
                headers={"Authorization": f"Bearer {access_token}"},
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"Pinterest board fetch failed: {response.text[:400]}")
        return response.json().get("items", [])

    def create_board(self, access_token: str, name: str, description: str = "") -> dict:
        with httpx.Client(timeout=60) as client:
            response = client.post(
                "https://api.pinterest.com/v5/boards",
                headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
                json={"name": name[:180], "description": description[:500]},
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"Pinterest board creation failed: {response.text[:400]}")
        return response.json()

    def create_pin(
        self,
        access_token: str,
        *,
        board_id: str,
        title: str,
        description: str,
        image_url: str,
        link: str = "",
    ) -> dict:
        payload = {
            "board_id": board_id,
            "title": title[:100],
            "description": description[:500],
            "media_source": {"source_type": "image_url", "url": image_url},
        }
        if link:
            payload["link"] = link
        with httpx.Client(timeout=120) as client:
            response = client.post(
                "https://api.pinterest.com/v5/pins",
                headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
                json=payload,
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"Pinterest pin creation failed: {response.text[:400]}")
        return response.json()

    def pin_analytics(self, access_token: str, pin_id: str, start_date: str, end_date: str) -> dict:
        with httpx.Client(timeout=60) as client:
            response = client.get(
                f"https://api.pinterest.com/v5/pins/{pin_id}/analytics",
                params={
                    "start_date": start_date,
                    "end_date": end_date,
                    "metric_types": "IMPRESSION,SAVE,CLICKTHROUGH",
                    "app_types": "ALL",
                },
                headers={"Authorization": f"Bearer {access_token}"},
            )
        if response.status_code == 403:
            return {"error": "analytics_not_authorized", "detail": response.text[:300]}
        if response.status_code >= 400:
            raise ExternalServiceError(f"Pinterest analytics failed: {response.text[:400]}")
        return response.json()
