from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx

from app.core.config import settings
from app.core.errors import ExternalServiceError
from app.integrations.base import OAuthPlatform, OAuthTokens

SCOPES = [
    "pages_show_list",
    "pages_read_engagement",
    "pages_manage_posts",
    "read_insights",
    "instagram_basic",
    "instagram_content_publish",
    "instagram_manage_insights",
    "business_management",
]


class MetaAdapter(OAuthPlatform):
    key = "meta"
    display_name = "Meta (Facebook & Instagram)"
    required_settings = ("meta_app_id", "meta_app_secret")

    @property
    def graph(self) -> str:
        return f"https://graph.facebook.com/{settings.meta_graph_version}"

    def authorize_url(self, state: str) -> str:
        self.require_configured()
        params = {
            "client_id": settings.meta_app_id,
            "redirect_uri": settings.meta_redirect_uri,
            "response_type": "code",
            "scope": ",".join(SCOPES),
            "state": state,
        }
        return f"https://www.facebook.com/{settings.meta_graph_version}/dialog/oauth?" + urlencode(params)

    def exchange_code(self, code: str) -> OAuthTokens:
        self.require_configured()
        with httpx.Client(timeout=60) as client:
            response = client.get(
                f"{self.graph}/oauth/access_token",
                params={
                    "client_id": settings.meta_app_id,
                    "client_secret": settings.meta_app_secret,
                    "redirect_uri": settings.meta_redirect_uri,
                    "code": code,
                },
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"Meta OAuth error: {response.text[:400]}")
        data = response.json()
        access_token = data["access_token"]
        expires_in = data.get("expires_in")
        with httpx.Client(timeout=60) as client:
            long_lived = client.get(
                f"{self.graph}/oauth/access_token",
                params={
                    "grant_type": "fb_exchange_token",
                    "client_id": settings.meta_app_id,
                    "client_secret": settings.meta_app_secret,
                    "fb_exchange_token": access_token,
                },
            )
        if long_lived.status_code < 400:
            data = long_lived.json()
            access_token = data.get("access_token", access_token)
            expires_in = data.get("expires_in", expires_in)
        return OAuthTokens(access_token=access_token, expires_in=expires_in, scopes=SCOPES)

    def refresh(self, refresh_token: str) -> OAuthTokens:
        raise ExternalServiceError(
            "Meta user tokens are exchanged for long-lived tokens; reconnect the account if expired."
        )

    def list_pages(self, user_token: str) -> list[dict]:
        with httpx.Client(timeout=60) as client:
            response = client.get(
                f"{self.graph}/me/accounts",
                params={
                    "fields": "id,name,access_token,fan_count,followers_count,"
                    "instagram_business_account{id,username,followers_count,media_count}",
                    "access_token": user_token,
                },
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"Meta pages fetch failed: {response.text[:400]}")
        return response.json().get("data", [])

    def publish_facebook_post(
        self,
        page_id: str,
        page_token: str,
        message: str,
        link: str | None = None,
        scheduled_at: datetime | None = None,
    ) -> dict:
        payload: dict = {"message": message, "access_token": page_token}
        if link:
            payload["link"] = link
        if scheduled_at:
            payload["published"] = "false"
            payload["scheduled_publish_time"] = int(scheduled_at.astimezone(timezone.utc).timestamp())
        with httpx.Client(timeout=60) as client:
            response = client.post(f"{self.graph}/{page_id}/feed", data=payload)
        if response.status_code >= 400:
            raise ExternalServiceError(f"Facebook publish failed: {response.text[:400]}")
        return response.json()

    def create_instagram_container(
        self, ig_user_id: str, page_token: str, caption: str, media_url: str, media_type: str = "IMAGE"
    ) -> str:
        payload: dict = {"caption": caption, "access_token": page_token}
        if media_type.upper() == "REELS":
            payload["media_type"] = "REELS"
            payload["video_url"] = media_url
        elif media_type.upper() == "VIDEO":
            payload["media_type"] = "VIDEO"
            payload["video_url"] = media_url
        else:
            payload["image_url"] = media_url
        with httpx.Client(timeout=120) as client:
            response = client.post(f"{self.graph}/{ig_user_id}/media", data=payload)
        if response.status_code >= 400:
            raise ExternalServiceError(f"Instagram container creation failed: {response.text[:400]}")
        return response.json()["id"]

    def publish_instagram_container(self, ig_user_id: str, page_token: str, creation_id: str) -> dict:
        with httpx.Client(timeout=120) as client:
            response = client.post(
                f"{self.graph}/{ig_user_id}/media_publish",
                data={"creation_id": creation_id, "access_token": page_token},
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"Instagram publish failed: {response.text[:400]}")
        return response.json()

    def instagram_insights(self, ig_user_id: str, page_token: str) -> dict:
        with httpx.Client(timeout=60) as client:
            response = client.get(
                f"{self.graph}/{ig_user_id}/insights",
                params={
                    "metric": "impressions,reach,profile_views",
                    "period": "day",
                    "access_token": page_token,
                },
            )
        if response.status_code >= 400:
            return {"error": "insights_unavailable", "detail": response.text[:300]}
        return response.json()

    def page_insights(self, page_id: str, page_token: str) -> dict:
        with httpx.Client(timeout=60) as client:
            response = client.get(
                f"{self.graph}/{page_id}/insights",
                params={"metric": "page_impressions,page_engaged_users", "period": "day", "access_token": page_token},
            )
        if response.status_code >= 400:
            return {"error": "insights_unavailable", "detail": response.text[:300]}
        return response.json()

    def fetch_instagram_profile(self, ig_user_id: str, page_token: str) -> dict:
        with httpx.Client(timeout=60) as client:
            response = client.get(
                f"{self.graph}/{ig_user_id}",
                params={"fields": "id,username,followers_count,media_count", "access_token": page_token},
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"Instagram profile fetch failed: {response.text[:400]}")
        return response.json()
