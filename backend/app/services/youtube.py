from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import (
    IntegrationNotConfiguredError,
    NotFoundError,
    ProviderNotConfiguredError,
    ValidationError,
)
from app.integrations.base import get_access_token, get_refresh_token
from app.integrations.youtube import YouTubeAdapter
from app.models.agent import AgentExecutionLog
from app.models.ai import IntegrationLog
from app.models.content import ContentProject
from app.models.monetization import RevenueRecord
from app.models.social import SocialAccount, SocialPost, SocialPostPlatform
from app.models.youtube import (
    YouTubeChannel,
    YouTubeMonetizationStatus,
    YouTubePlaylist,
    YouTubeVideo,
    YouTubeVideoAnalytics,
)
from app.services.agent_registry import resolve_agent
from app.services.budget import BudgetService

YPP_REFERENCE = {
    "source": "https://support.google.com/youtube/answer/72851",
    "note": (
        "Reference snapshot of publicly documented YouTube Partner Program thresholds. "
        "YouTube may change requirements and makes all approval decisions. Always verify the current "
        "official requirements before applying. This system does not promise monetization approval."
    ),
    "subscribers_required": 1000,
    "watch_hours_required": 4000,
    "shorts_views_required": 10_000_000,
}
LOWER_TIER_REFERENCE = {
    "source": "https://support.google.com/youtube/answer/72851",
    "subscribers_required": 500,
    "watch_hours_required": 3000,
    "shorts_views_required": 3_000_000,
    "uploads_required": 3,
}


class YouTubeService:
    def __init__(self, db: Session):
        self.db = db
        self.adapter = YouTubeAdapter()

    def _account_for_channel(self, channel: YouTubeChannel) -> SocialAccount:
        account = (
            self.db.get(SocialAccount, channel.social_account_id) if channel.social_account_id else None
        )
        if not account:
            account = self.db.scalar(
                select(SocialAccount).where(
                    SocialAccount.business_id == channel.business_id,
                    SocialAccount.platform_key == "youtube",
                    SocialAccount.status == "connected",
                )
            )
        if not account:
            raise IntegrationNotConfiguredError(
                "No connected YouTube account is linked to this channel.",
                details={"status": "awaiting_credentials"},
            )
        return account

    def _token(self, account: SocialAccount) -> str:
        if account.status != "connected":
            raise IntegrationNotConfiguredError("YouTube account is not connected.")
        return get_access_token(self.db, account)

    # ------------------------------------------------------------ channel management
    def _manage_token(self, account: SocialAccount) -> str:
        from app.integrations.youtube import MANAGE_SCOPE

        if MANAGE_SCOPE not in (account.scopes or []):
            raise IntegrationNotConfiguredError(
                "YouTube was connected without the 'manage' permission. Disconnect and connect YouTube again "
                "in Social Channels to let AI employees edit videos, playlists and the channel profile.",
                details={"status": "reconnect_required", "missing_scope": MANAGE_SCOPE},
            )
        return self._token(account)

    def _video_account(self, video: YouTubeVideo) -> tuple[YouTubeChannel, SocialAccount]:
        channel = self.db.get(YouTubeChannel, video.channel_id)
        if not channel:
            raise NotFoundError("YouTube channel for this video was not found")
        return channel, self._account_for_channel(channel)

    def update_video_metadata(
        self,
        video: YouTubeVideo,
        *,
        title: str | None = None,
        description: str | None = None,
        tags: list[str] | None = None,
    ) -> YouTubeVideo:
        _, account = self._video_account(video)
        token = self._manage_token(account)
        self.adapter.update_video(token, video.video_id, title=title, description=description, tags=tags)
        if title is not None:
            video.title = title[:300]
        if description is not None:
            video.description = description
        if tags is not None:
            video.tags = tags
        self.db.add(video)
        self.db.commit()
        self.db.refresh(video)
        return video

    def set_video_privacy(
        self, video: YouTubeVideo, privacy: str, publish_at: datetime | None = None
    ) -> YouTubeVideo:
        if privacy not in {"public", "unlisted", "private"}:
            raise ValidationError("privacy must be public, unlisted or private")
        _, account = self._video_account(video)
        token = self._manage_token(account)
        self.adapter.set_video_status(token, video.video_id, privacy=privacy, publish_at=publish_at)
        video.privacy = "private" if publish_at else privacy
        video.publish_at = publish_at
        video.status = "scheduled" if publish_at else ("published" if privacy == "public" else video.status)
        self.db.add(video)
        self.db.commit()
        self.db.refresh(video)
        return video

    def add_video_to_playlist(self, video: YouTubeVideo, playlist_title: str, description: str = "") -> dict:
        _, account = self._video_account(video)
        token = self._manage_token(account)
        playlist_id = self.adapter.find_or_create_playlist(token, playlist_title, description)
        outcome = self.adapter.add_to_playlist(token, playlist_id, video.video_id)
        return {"playlist_id": playlist_id, "playlist_title": playlist_title, "result": outcome}

    def update_channel_profile(
        self, channel: YouTubeChannel, *, description: str | None = None, keywords: str | None = None
    ) -> dict:
        account = self._account_for_channel(channel)
        token = self._manage_token(account)
        self.adapter.update_channel_profile(
            token, channel.channel_id, description=description, keywords=keywords
        )
        return {"channel_id": channel.channel_id, "description_updated": description is not None,
                "keywords_updated": keywords is not None}

    def sync_channel(self, account: SocialAccount) -> dict:
        token = self._token(account)
        info = self.adapter.fetch_channel(token)
        channel = self.db.scalar(select(YouTubeChannel).where(YouTubeChannel.channel_id == info["channel_id"]))
        if channel and channel.business_id != account.business_id:
            raise IntegrationNotConfiguredError("Channel belongs to another business")
        if not channel:
            channel = YouTubeChannel(
                business_id=account.business_id,
                social_account_id=account.id,
                channel_id=info["channel_id"],
            )
            self.db.add(channel)
        channel.social_account_id = account.id
        channel.title = info["title"]
        channel.description = info["description"]
        channel.custom_url = info["custom_url"]
        channel.subscriber_count = info["subscriber_count"]
        channel.video_count = info["video_count"]
        channel.view_count = info["view_count"]
        channel.status = "connected"
        channel.last_synced_at = datetime.now(timezone.utc)
        account.account_name = info["title"]
        account.external_id = info["channel_id"]
        account.followers = info["subscriber_count"]
        account.meta = {**(account.meta or {}), "uploads_playlist_id": info.get("uploads_playlist_id", "")}
        self.db.add_all([channel, account])
        self.db.commit()
        self.db.refresh(channel)

        synced_videos = 0
        uploads_playlist = info.get("uploads_playlist_id")
        if uploads_playlist:
            try:
                uploads = self.adapter.list_uploads(token, uploads_playlist, max_results=30)
            except Exception as exc:
                uploads = []
                self.db.add(
                    IntegrationLog(
                        integration_key="youtube",
                        business_id=account.business_id,
                        action="list_uploads",
                        status="error",
                        message=str(exc)[:1500],
                    )
                )
            for item in uploads:
                if not item.get("video_id"):
                    continue
                video = self.db.scalar(
                    select(YouTubeVideo).where(YouTubeVideo.video_id == item["video_id"])
                )
                if not video:
                    video = YouTubeVideo(
                        channel_id=channel.id,
                        business_id=account.business_id,
                        video_id=item["video_id"],
                        title=item.get("title") or "",
                        description=item.get("description") or "",
                        status="uploaded",
                    )
                    self.db.add(video)
                    self.db.flush()
                synced_videos += 1
                self._sync_video_analytics(video, token)
            self.db.commit()

        self.db.add(
            AgentExecutionLog(
                agent_id=(resolve_agent(self.db, account.business_id, "youtube_manager").id
                          if resolve_agent(self.db, account.business_id, "youtube_manager") else None),
                business_id=account.business_id,
                step="youtube_sync",
                status="success",
                input_summary=f"Sync channel {channel.channel_id}",
                output_summary=f"Channel stats updated; {synced_videos} videos reconciled.",
                meta={"videos": synced_videos},
            )
        )
        self.db.commit()
        return {
            "channel_id": channel.channel_id,
            "title": channel.title,
            "subscribers": channel.subscriber_count,
            "videos_synced": synced_videos,
            "status": "synced",
        }

    def _sync_video_analytics(self, video: YouTubeVideo, token: str) -> None:
        end = date.today()
        start = end - timedelta(days=28)
        try:
            data = self.adapter.video_analytics(
                token, video.video_id, start.isoformat(), end.isoformat()
            )
        except Exception:
            return
        if data.get("error"):
            return
        self.db.add(
            YouTubeVideoAnalytics(
                youtube_video_id=video.id,
                captured_at=datetime.now(timezone.utc),
                views=int(data.get("views") or 0),
                watch_time_minutes=int(data.get("watch_time_minutes") or 0),
                average_view_duration_seconds=int(data.get("average_view_duration_seconds") or 0),
                average_view_percentage=(
                    Decimal(str(data["average_view_percentage"]))
                    if data.get("average_view_percentage") is not None
                    else None
                ),
                subscribers_gained=int(data.get("subscribers_gained") or 0),
            )
        )

    def sync_monetary_analytics(self, channel: YouTubeChannel) -> dict:
        account = self._account_for_channel(channel)
        token = self._token(account)
        end = date.today()
        start = end.replace(day=1)
        data = self.adapter.monetary_analytics(token, start.isoformat(), end.isoformat())
        if not data.get("authorized"):
            return {
                "status": "not_authorized",
                "detail": "Monetary analytics scope is not authorized for this account or requires platform approval.",
            }
        values = data.get("values") or {}
        revenue = values.get("estimatedRevenue")
        if revenue is None:
            return {"status": "no_data", "values": values}
        amount = Decimal(str(revenue)).quantize(Decimal("0.01"))
        if amount <= 0:
            return {"status": "no_revenue_recorded", "values": values}
        period = start.strftime("%Y-%m")
        marker = f"youtube:{channel.channel_id}:{period}"
        candidates = self.db.scalars(
            select(RevenueRecord).where(
                RevenueRecord.business_id == channel.business_id,
                RevenueRecord.source_type == "advertising",
                RevenueRecord.period == period,
            )
        ).all()
        marker_exists = any((record.meta or {}).get("marker") == marker for record in candidates)
        if marker_exists:
            return {"status": "already_recorded", "amount": str(amount)}
        record = RevenueRecord(
            business_id=channel.business_id,
            source_type="advertising",
            description=f"YouTube estimated revenue {period} (estimated by YouTube Analytics, not a payout)",
            amount=amount,
            currency="USD",
            status="estimated",
            period=period,
            meta={
                "marker": marker,
                "source": "youtube_analytics_monetary",
                "channel_id": channel.channel_id,
                "captured_at": datetime.now(timezone.utc).isoformat(),
                **{k: str(v) for k, v in values.items()},
            },
        )
        self.db.add(record)
        self.db.commit()
        return {"status": "recorded_estimated", "amount": str(amount), "note": "Estimated, not recognized income."}

    def monetization_readiness(self, channel: YouTubeChannel) -> YouTubeMonetizationStatus:
        account = self._account_for_channel(channel)
        token = self._token(account)
        self.sync_channel(account)
        self.db.refresh(channel)
        end = date.today()
        watch_hours = None
        shorts_views = None
        detail = []
        watch = self.adapter.query_analytics(
            token,
            metrics="estimatedMinutesWatched",
            start_date=(end - timedelta(days=365)).isoformat(),
            end_date=end.isoformat(),
        )
        if watch.get("authorized") and watch.get("rows"):
            watch_hours = int(sum(float(row.get("estimatedMinutesWatched") or 0) for row in watch["rows"]) / 60)
        else:
            detail.append("Watch hours could not be retrieved (analytics scope not authorized).")
        shorts = self.adapter.query_analytics(
            token,
            metrics="views",
            dimensions="creatorContentType",
            start_date=(end - timedelta(days=90)).isoformat(),
            end_date=end.isoformat(),
        )
        if shorts.get("authorized") and shorts.get("rows"):
            shorts_views = int(
                sum(float(row.get("views") or 0) for row in shorts["rows"] if str(row.get("creatorContentType", "")).upper() == "SHORTS")
            )
        else:
            detail.append("Shorts views could not be retrieved (dimension/report unavailable or unauthorized).")

        subscribers = channel.subscriber_count
        meets_upper = (
            subscribers >= YPP_REFERENCE["subscribers_required"]
            and (
                (watch_hours is not None and watch_hours >= YPP_REFERENCE["watch_hours_required"])
                or (shorts_views is not None and shorts_views >= YPP_REFERENCE["shorts_views_required"])
            )
        )
        meets_lower = (
            subscribers >= LOWER_TIER_REFERENCE["subscribers_required"]
            and channel.video_count >= LOWER_TIER_REFERENCE["uploads_required"]
            and (
                (watch_hours is not None and watch_hours >= LOWER_TIER_REFERENCE["watch_hours_required"])
                or (shorts_views is not None and shorts_views >= LOWER_TIER_REFERENCE["shorts_views_required"])
            )
        )
        if watch_hours is None and shorts_views is None:
            status = "unknown_insufficient_authorized_data"
        elif meets_upper:
            status = "reference_upper_threshold_met"
        elif meets_lower:
            status = "reference_lower_threshold_met"
        else:
            status = "reference_threshold_not_met"

        from app.models.content import ContentReview

        reviews = self.db.scalars(
            select(ContentReview).where(
                ContentReview.business_id == channel.business_id,
                ContentReview.review_type.in_(["compliance", "platform_policy"]),
            )
        ).all()
        policy_compliant = bool(reviews) and all(r.status == "passed" for r in reviews)

        record = YouTubeMonetizationStatus(
            channel_id=channel.id,
            business_id=channel.business_id,
            subscriber_count=subscribers,
            public_watch_hours=watch_hours or 0,
            shorts_views_90d=shorts_views or 0,
            eligibility_conditions={
                "reference": YPP_REFERENCE,
                "lower_tier_reference": LOWER_TIER_REFERENCE,
                "actual": {
                    "subscribers": subscribers,
                    "watch_hours_365d": watch_hours,
                    "shorts_views_90d": shorts_views,
                    "public_videos": channel.video_count,
                },
                "meets_upper_reference": meets_upper,
                "meets_lower_reference": meets_lower,
                "retrieval_notes": detail,
            },
            policy_compliant=policy_compliant,
            application_status=status,
            source_note=YPP_REFERENCE["note"],
            notes=(
                "Eligibility shown is calculated against a reference snapshot, not an official decision. "
                "AI content must remain original and valuable; mass-produced low-value content risks monetization."
            ),
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def upload_from_project(
        self,
        channel: YouTubeChannel,
        project: ContentProject,
        *,
        title: str,
        description: str,
        tags: list[str],
        privacy: str,
        publish_at: datetime | None,
    ) -> dict:
        account = self._account_for_channel(channel)
        video_asset = None
        from app.models.content import ContentAsset

        video_asset = self.db.scalar(
            select(ContentAsset)
            .where(ContentAsset.project_id == project.id, ContentAsset.asset_type == "video")
            .order_by(ContentAsset.created_at.desc())
        )
        if not video_asset:
            raise NotFoundError("No rendered video asset exists for this project. Render the video first.")
        post = SocialPost(
            business_id=project.business_id,
            content_project_id=project.id,
            title=title,
            caption=description,
            hashtags=tags,
            media_urls=[video_asset.storage_url],
            status="draft",
            scheduled_at=publish_at,
        )
        self.db.add(post)
        self.db.flush()
        target = SocialPostPlatform(
            social_post_id=post.id,
            social_account_id=account.id,
            platform_key="youtube",
            status="pending",
        )
        self.db.add(target)
        account.meta = {**(account.meta or {}), "default_privacy": privacy}
        self.db.add(account)
        self.db.commit()
        from app.services.social import SocialService

        return SocialService(self.db).publish_post(post)


RETENTION_DAYS = 30  # YouTube Developer Policies: refresh or delete stored API data within 30 days.
# Owner preferences (not YouTube API data) that survive the retention sweep.
OWNER_SETTINGS = ("default_privacy", "category_id", "language", "default_playlist")


def enforce_youtube_data_retention(db: Session, now: datetime | None = None) -> dict:
    """Refresh data of connected channels and delete API data of channels disconnected 30+ days ago."""
    from sqlalchemy import delete

    now = now or datetime.now(timezone.utc)
    refreshed, failed, deleted = 0, 0, 0
    service = YouTubeService(db)
    for account in db.scalars(
        select(SocialAccount).where(SocialAccount.platform_key == "youtube", SocialAccount.status == "connected")
    ).all():
        try:
            service.sync_channel(account)
            refreshed += 1
        except Exception:  # an expired grant must not block the retention sweep
            db.rollback()
            failed += 1

    cutoff = now - timedelta(days=RETENTION_DAYS)
    for channel in db.scalars(select(YouTubeChannel)).all():
        account = db.get(SocialAccount, channel.social_account_id) if channel.social_account_id else None
        if account and account.status == "connected":
            continue
        changed_at = account.updated_at if account and account.updated_at else channel.updated_at
        if changed_at and changed_at.tzinfo is None:
            changed_at = changed_at.replace(tzinfo=timezone.utc)
        if changed_at and changed_at > cutoff:
            continue
        video_ids = [v.id for v in db.scalars(select(YouTubeVideo).where(YouTubeVideo.channel_id == channel.id))]
        if video_ids:
            db.execute(delete(YouTubeVideoAnalytics).where(YouTubeVideoAnalytics.youtube_video_id.in_(video_ids)))
            db.execute(delete(YouTubeVideo).where(YouTubeVideo.id.in_(video_ids)))
        db.execute(delete(YouTubeMonetizationStatus).where(YouTubeMonetizationStatus.channel_id == channel.id))
        db.execute(delete(YouTubePlaylist).where(YouTubePlaylist.channel_id == channel.id))
        if account:
            account.meta = {k: v for k, v in (account.meta or {}).items() if k in OWNER_SETTINGS}
            account.followers = 0
            account.error_note = "YouTube API data deleted after 30 days without an active connection."
            db.add(account)
        db.delete(channel)
        deleted += 1
    db.commit()
    return {"refreshed": refreshed, "refresh_failed": failed, "channels_deleted": deleted}

