from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ExternalServiceError, IntegrationNotConfiguredError
from app.integrations.base import OAuthPlatform, OAuthTokens, get_access_token
from app.models.social import SocialAccount

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/yt-analytics-monetary.readonly",
]


class YouTubeAdapter(OAuthPlatform):
    key = "youtube"
    display_name = "YouTube"
    required_settings = ("youtube_client_id", "youtube_client_secret")

    def authorize_url(self, state: str) -> str:
        self.require_configured()
        params = {
            "client_id": settings.youtube_client_id,
            "redirect_uri": settings.youtube_redirect_uri,
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent",
            "state": state,
        }
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params)

    def exchange_code(self, code: str) -> OAuthTokens:
        self.require_configured()
        with httpx.Client(timeout=60) as client:
            response = client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": settings.youtube_client_id,
                    "client_secret": settings.youtube_client_secret,
                    "code": code,
                    "grant_type": "authorization_code",
                    "redirect_uri": settings.youtube_redirect_uri,
                },
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"YouTube OAuth error: {response.text[:400]}")
        data = response.json()
        return OAuthTokens(
            access_token=data["access_token"],
            refresh_token=data.get("refresh_token", ""),
            expires_in=data.get("expires_in"),
            refresh_expires_in=data.get("refresh_token_expires_in"),
            scopes=(data.get("scope") or "").split(),
        )

    def refresh(self, refresh_token: str) -> OAuthTokens:
        self.require_configured()
        with httpx.Client(timeout=60) as client:
            response = client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": settings.youtube_client_id,
                    "client_secret": settings.youtube_client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"YouTube token refresh error: {response.text[:400]}")
        data = response.json()
        return OAuthTokens(
            access_token=data["access_token"],
            refresh_token=data.get("refresh_token", refresh_token),
            expires_in=data.get("expires_in"),
            scopes=(data.get("scope") or "").split(),
        )

    def fetch_channel(self, access_token: str) -> dict:
        with httpx.Client(timeout=60) as client:
            response = client.get(
                "https://www.googleapis.com/youtube/v3/channels",
                params={"part": "snippet,statistics,contentDetails", "mine": "true"},
                headers={"Authorization": f"Bearer {access_token}"},
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"YouTube channel fetch failed: {response.text[:400]}")
        items = response.json().get("items", [])
        if not items:
            raise ExternalServiceError("No YouTube channel found for the authorized account")
        channel = items[0]
        snippet = channel.get("snippet", {})
        stats = channel.get("statistics", {})
        content = channel.get("contentDetails", {})
        return {
            "channel_id": channel["id"],
            "title": snippet.get("title", ""),
            "description": snippet.get("description", ""),
            "custom_url": snippet.get("customUrl", ""),
            "subscriber_count": int(stats.get("subscriberCount") or 0),
            "video_count": int(stats.get("videoCount") or 0),
            "view_count": int(stats.get("viewCount") or 0),
            "uploads_playlist_id": (content.get("relatedPlaylists") or {}).get("uploads", ""),
        }

    def list_uploads(self, access_token: str, uploads_playlist_id: str, max_results: int = 50) -> list[dict]:
        videos: list[dict] = []
        page_token = None
        while len(videos) < max_results:
            params = {
                "part": "snippet,contentDetails",
                "playlistId": uploads_playlist_id,
                "maxResults": min(50, max_results - len(videos)),
            }
            if page_token:
                params["pageToken"] = page_token
            with httpx.Client(timeout=60) as client:
                response = client.get(
                    "https://www.googleapis.com/youtube/v3/playlistItems",
                    params=params,
                    headers={"Authorization": f"Bearer {access_token}"},
                )
            if response.status_code >= 400:
                raise ExternalServiceError(f"YouTube playlist fetch failed: {response.text[:400]}")
            data = response.json()
            for item in data.get("items", []):
                videos.append(
                    {
                        "video_id": (item.get("contentDetails") or {}).get("videoId") or item["snippet"].get("resourceId", {}).get("videoId"),
                        "title": item["snippet"].get("title", ""),
                        "description": item["snippet"].get("description", ""),
                        "published_at": item["snippet"].get("publishedAt"),
                    }
                )
            page_token = data.get("nextPageToken")
            if not page_token:
                break
        return videos

    def query_analytics(
        self,
        access_token: str,
        *,
        metrics: str,
        start_date: str,
        end_date: str,
        dimensions: str = "",
        filters: str = "",
        sort: str = "",
    ) -> dict:
        params = {
            "ids": "channel==MINE",
            "startDate": start_date,
            "endDate": end_date,
            "metrics": metrics,
        }
        if dimensions:
            params["dimensions"] = dimensions
        if filters:
            params["filters"] = filters
        if sort:
            params["sort"] = sort
        with httpx.Client(timeout=60) as client:
            response = client.get(
                "https://youtubeanalytics.googleapis.com/v2/reports",
                params=params,
                headers={"Authorization": f"Bearer {access_token}"},
            )
        if response.status_code == 403:
            return {"authorized": False, "detail": response.text[:400]}
        if response.status_code >= 400:
            raise ExternalServiceError(f"YouTube Analytics error: {response.text[:400]}")
        data = response.json()
        headers = [col["name"] for col in data.get("columnHeaders", [])]
        rows = [dict(zip(headers, row)) for row in data.get("rows", [])]
        return {"authorized": True, "columns": headers, "rows": rows}

    def upload_video(
        self,
        access_token: str,
        *,
        file_path: Path,
        title: str,
        description: str,
        tags: list[str],
        privacy_status: str = "private",
        publish_at: datetime | None = None,
        category_id: str = "22",
        language: str | None = None,
        contains_synthetic_media: bool = True,
    ) -> dict:
        if not file_path.exists():
            raise ExternalServiceError("Video file missing for upload")
        size = file_path.stat().st_size
        snippet = {"title": title[:100], "description": description[:5000], "tags": tags[:500], "categoryId": category_id}
        if language:
            snippet["defaultLanguage"] = language
            snippet["defaultAudioLanguage"] = language
        metadata = {
            "snippet": snippet,
            # YouTube requires disclosure of realistic altered or synthetic (AI) media.
            "status": {
                "privacyStatus": privacy_status,
                "selfDeclaredMadeForKids": False,
                "containsSyntheticMedia": contains_synthetic_media,
            },
        }
        if publish_at:
            metadata["status"]["privacyStatus"] = "private"
            metadata["status"]["publishAt"] = publish_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        with httpx.Client(timeout=120) as client:
            init = client.post(
                "https://www.googleapis.com/upload/youtube/v3/videos",
                params={"uploadType": "resumable", "part": "snippet,status"},
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "X-Upload-Content-Type": "video/mp4",
                    "X-Upload-Content-Length": str(size),
                },
                json=metadata,
            )
        if init.status_code >= 400:
            raise ExternalServiceError(f"YouTube upload init failed: {init.text[:500]}")
        location = init.headers.get("Location")
        if not location:
            raise ExternalServiceError("YouTube did not return a resumable upload URL")
        with httpx.Client(timeout=900) as client:
            upload = client.put(
                location,
                content=file_path.read_bytes(),
                headers={"Content-Type": "video/mp4", "Content-Length": str(size)},
            )
        if upload.status_code >= 400:
            raise ExternalServiceError(f"YouTube upload failed: {upload.text[:500]}")
        data = upload.json()
        return {"video_id": data.get("id"), "status": data.get("status", {}), "snippet": data.get("snippet", {})}

    def set_thumbnail(self, access_token: str, video_id: str, image_path: Path) -> dict:
        """Upload a custom thumbnail (needs a phone-verified channel; images must be under 2 MB)."""
        if not image_path.exists():
            raise ExternalServiceError("Thumbnail file missing for upload")
        data = image_path.read_bytes()
        if len(data) > 2 * 1024 * 1024:
            raise ExternalServiceError("Thumbnail is larger than YouTube's 2 MB limit")
        mime = "image/png" if image_path.suffix.lower() == ".png" else "image/jpeg"
        with httpx.Client(timeout=120) as client:
            response = client.post(
                "https://www.googleapis.com/upload/youtube/v3/thumbnails/set",
                params={"videoId": video_id, "uploadType": "media"},
                headers={"Authorization": f"Bearer {access_token}", "Content-Type": mime},
                content=data,
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"YouTube thumbnail upload failed: {response.text[:400]}")
        return response.json()

    def update_video(self, access_token: str, video_id: str, **fields) -> dict:
        part_map = {"title": "snippet.title", "description": "snippet.description", "tags": "snippet.tags", "category_id": "snippet.categoryId"}
        snippet: dict = {}
        for key, value in fields.items():
            if key in part_map and value is not None:
                snippet[key] = value
        if not snippet:
            raise ExternalServiceError("No supported metadata fields supplied")
        body = {"id": video_id, "snippet": snippet}
        with httpx.Client(timeout=60) as client:
            response = client.put(
                "https://www.googleapis.com/youtube/v3/videos",
                params={"part": "snippet"},
                headers={"Authorization": f"Bearer {access_token}"},
                json=body,
            )
        if response.status_code >= 400:
            raise ExternalServiceError(f"YouTube metadata update failed: {response.text[:400]}")
        return response.json()

    def video_analytics(self, access_token: str, video_id: str, start: str, end: str) -> dict:
        params = {
            "ids": "channel==MINE",
            "startDate": start,
            "endDate": end,
            "metrics": "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscriberGain",
            "dimensions": "video",
            "filters": f"video=={video_id}",
        }
        with httpx.Client(timeout=60) as client:
            response = client.get(
                "https://youtubeanalytics.googleapis.com/v2/reports",
                params=params,
                headers={"Authorization": f"Bearer {access_token}"},
            )
        if response.status_code == 403:
            return {"error": "analytics_not_authorized", "detail": response.text[:400]}
        if response.status_code >= 400:
            raise ExternalServiceError(f"YouTube Analytics error: {response.text[:400]}")
        data = response.json()
        headers = [col["name"] for col in data.get("columnHeaders", [])]
        row = (data.get("rows") or [[0] * len(headers)])[0]
        values = dict(zip(headers, row))
        return {
            "views": int(values.get("views") or 0),
            "watch_time_minutes": int(values.get("estimatedMinutesWatched") or 0),
            "average_view_duration_seconds": int(values.get("averageViewDuration") or 0),
            "average_view_percentage": values.get("averageViewPercentage"),
            "subscribers_gained": int(values.get("subscriberGain") or 0),
        }

    def monetary_analytics(self, access_token: str, start: str, end: str) -> dict:
        params = {
            "ids": "channel==MINE",
            "startDate": start,
            "endDate": end,
            "metrics": "estimatedRevenue,estimatedAdRevenue,estimatedRedPartnerRevenue",
        }
        with httpx.Client(timeout=60) as client:
            response = client.get(
                "https://youtubeanalytics.googleapis.com/v2/reports",
                params=params,
                headers={"Authorization": f"Bearer {access_token}"},
            )
        if response.status_code == 403:
            return {"authorized": False, "detail": response.text[:400]}
        if response.status_code >= 400:
            raise ExternalServiceError(f"YouTube monetary analytics error: {response.text[:400]}")
        data = response.json()
        headers = [col["name"] for col in data.get("columnHeaders", [])]
        row = (data.get("rows") or [[0] * len(headers)])[0]
        return {"authorized": True, "values": dict(zip(headers, row))}


def youtube_adapter_configured() -> bool:
    return bool(settings.youtube_client_id and settings.youtube_client_secret)


def require_youtube_config() -> None:
    if not youtube_adapter_configured():
        raise IntegrationNotConfiguredError(
            "YouTube integration requires YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET.",
            details={"status": "awaiting_credentials"},
        )
