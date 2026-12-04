from __future__ import annotations

from pathlib import Path
from urllib.parse import urlencode

import httpx

from app.core.config import settings
from app.core.errors import ExternalServiceError
from app.integrations.base import OAuthPlatform, OAuthTokens

SCOPES = ["user.info.basic", "video.publish", "video.upload"]


class TikTokAdapter(OAuthPlatform):
    key = "tiktok"
    display_name = "TikTok"
    required_settings = ("tiktok_client_key", "tiktok_client_secret")

    def authorize_url(self, state: str) -> str:
        self.require_configured()
        params = {
            "client_key": settings.tiktok_client_key,
            "scope": ",".join(SCOPES),
            "response_type": "code",
            "redirect_uri": settings.tiktok_redirect_uri,
            "state": state,
        }
        return "https://www.tiktok.com/v2/auth/authorize/?" + urlencode(params)

    def exchange_code(self, code: str) -> OAuthTokens:
        self.require_configured()
        with httpx.Client(timeout=60) as client:
            response = client.post(
                "https://open.tiktokapis.com/v2/oauth/token/",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                data={
                    "client_key": settings.tiktok_client_key,
                    "client_secret": settings.tiktok_client_secret,
                    "code": code,
                    "grant_type": "authorization_code",
                    "redirect_uri": settings.tiktok_redirect_uri,
                },
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"TikTok OAuth error: {response.text[:400]}")
        data = response.json()
        if data.get("error"):
            raise ExternalServiceError(f"TikTok OAuth error: {data.get('error_description', data['error'])}")
        return OAuthTokens(
            access_token=data["access_token"],
            refresh_token=data.get("refresh_token", ""),
            expires_in=data.get("expires_in"),
            refresh_expires_in=data.get("refresh_expires_in"),
            scopes=(data.get("scope") or "").split(","),
        )

    def refresh(self, refresh_token: str) -> OAuthTokens:
        self.require_configured()
        with httpx.Client(timeout=60) as client:
            response = client.post(
                "https://open.tiktokapis.com/v2/oauth/token/",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                data={
                    "client_key": settings.tiktok_client_key,
                    "client_secret": settings.tiktok_client_secret,
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                },
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"TikTok refresh error: {response.text[:400]}")
        data = response.json()
        return OAuthTokens(
            access_token=data["access_token"],
            refresh_token=data.get("refresh_token", refresh_token),
            expires_in=data.get("expires_in"),
            refresh_expires_in=data.get("refresh_expires_in"),
        )

    def fetch_user(self, access_token: str) -> dict:
        with httpx.Client(timeout=60) as client:
            response = client.get(
                "https://open.tiktokapis.com/v2/user/info/",
                params={
                    "fields": "open_id,union_id,display_name,avatar_url,follower_count,following_count,likes_count"
                },
                headers={"Authorization": f"Bearer {access_token}"},
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"TikTok user fetch failed: {response.text[:400]}")
        data = response.json().get("data", {}).get("user", {})
        if not data:
            raise ExternalServiceError("TikTok returned no user data")
        return data

    def publish_video(
        self,
        access_token: str,
        *,
        file_path: Path,
        title: str,
        privacy_level: str = "SELF_ONLY",
    ) -> dict:
        if not file_path.exists():
            raise ExternalServiceError("Video file missing for TikTok upload")
        size = file_path.stat().st_size
        with httpx.Client(timeout=120) as client:
            init = client.post(
                "https://open.tiktokapis.com/v2/post/publish/video/init/",
                headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
                json={
                    "post_info": {
                        "title": title[:2200],
                        "privacy_level": privacy_level,
                        "disable_duet": False,
                        "disable_comment": False,
                        "disable_stitch": False,
                    },
                    "source_info": {
                        "source": "FILE_UPLOAD",
                        "video_size": size,
                        "chunk_size": size,
                        "total_chunk_count": 1,
                    },
                },
            )
        if init.status_code >= 400:
            raise ExternalServiceError(f"TikTok publish init failed: {init.text[:500]}")
        data = init.json().get("data", {})
        upload_url = data.get("upload_url")
        publish_id = data.get("publish_id")
        if not upload_url:
            raise ExternalServiceError(f"TikTok did not return an upload URL: {init.text[:300]}")
        with httpx.Client(timeout=900) as client:
            upload = client.put(
                upload_url,
                content=file_path.read_bytes(),
                headers={
                    "Content-Type": "video/mp4",
                    "Content-Range": f"bytes 0-{size - 1}/{size}",
                    "Content-Length": str(size),
                },
            )
        if upload.status_code >= 400:
            raise ExternalServiceError(f"TikTok upload failed: {upload.text[:500]}")
        return {"publish_id": publish_id, "status": "processing"}

    def fetch_publish_status(self, access_token: str, publish_id: str) -> dict:
        with httpx.Client(timeout=60) as client:
            response = client.post(
                "https://open.tiktokapis.com/v2/post/publish/status/fetch/",
                headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
                json={"publish_id": publish_id},
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"TikTok status fetch failed: {response.text[:400]}")
        return response.json().get("data", {})
