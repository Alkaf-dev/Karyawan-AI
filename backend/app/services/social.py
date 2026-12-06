from __future__ import annotations

import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.crypto import token_cipher
from app.core.errors import (
    ExternalServiceError,
    IntegrationNotConfiguredError,
    NotFoundError,
    PlatformCapabilityError,
    ValidationError,
)
from app.integrations.base import (
    create_oauth_state,
    get_access_token,
    get_refresh_token,
    store_account_tokens,
    verify_oauth_state,
)
from app.integrations.meta import MetaAdapter
from app.integrations.pinterest import PinterestAdapter
from app.integrations.tiktok import TikTokAdapter
from app.integrations.x_api import XAdapter, generate_pkce_pair
from app.integrations.youtube import YouTubeAdapter
from app.models.agent import AgentExecutionLog, AgentMessage
from app.models.ai import APIIntegration, IntegrationLog
from app.models.business import Business
from app.models.social import (
    PublishingJob,
    PublishingLog,
    SocialAccount,
    SocialAnalytics,
    SocialPlatform,
    SocialPost,
    SocialPostPlatform,
)
from app.models.user import Notification
from app.models.workflow import ApprovalRequest
from app.services.office_events import record_office_event
from app.models.youtube import YouTubeChannel, YouTubeVideo
from app.services.agent_registry import resolve_agent
from app.services.storage import get_storage

PLATFORM_REGISTRY: dict[str, dict] = {
    "youtube": {
        "name": "YouTube",
        "docs_url": "https://developers.google.com/youtube/v3",
        "capabilities": {
            "oauth": "implemented",
            "video_publish": "implemented_requires_youtube_upload_scope",
            "native_scheduling": "implemented_private_with_publish_at",
            "channel_analytics": "implemented_requires_yt_analytics_scope",
            "monetary_analytics": "requires_platform_approval",
            "comments": "not_implemented",
            "webhooks": "not_implemented",
        },
    },
    "instagram": {
        "name": "Instagram",
        "docs_url": "https://developers.facebook.com/docs/instagram-platform",
        "capabilities": {
            "oauth": "implemented",
            "image_publish": "implemented_requires_ig_content_publish",
            "reels_publish": "implemented_requires_ig_content_publish",
            "native_scheduling": "not_supported_by_meta_api",
            "analytics": "implemented_requires_instagram_manage_insights",
            "comments": "not_implemented",
            "webhooks": "not_implemented",
        },
    },
    "facebook": {
        "name": "Facebook Pages",
        "docs_url": "https://developers.facebook.com/docs/pages-api",
        "capabilities": {
            "oauth": "implemented",
            "page_publish": "implemented_requires_pages_manage_posts",
            "native_scheduling": "implemented_via_scheduled_publish_time",
            "analytics": "implemented_requires_read_insights",
            "comments": "not_implemented",
            "webhooks": "not_implemented",
        },
    },
    "tiktok": {
        "name": "TikTok",
        "docs_url": "https://developers.tiktok.com/doc/content-posting-api-get-started",
        "capabilities": {
            "oauth": "implemented",
            "video_publish": "requires_tiktok_app_audit_approval",
            "native_scheduling": "not_supported_in_this_build",
            "public_posting": "requires_approved_content_posting_api_access",
            "analytics": "limited_user_info_only",
            "comments": "not_implemented",
            "webhooks": "not_implemented",
        },
    },
    "x": {
        "name": "X",
        "docs_url": "https://docs.x.com/x-api",
        "capabilities": {
            "oauth": "implemented_oauth2_pkce",
            "text_publish": "implemented_requires_tweet_write",
            "media_publish": "not_implemented",
            "native_scheduling": "not_supported_by_x_api",
            "analytics": "limited_public_metrics",
            "comments": "not_implemented",
            "webhooks": "not_implemented",
        },
    },
    "pinterest": {
        "name": "Pinterest",
        "docs_url": "https://developers.pinterest.com/docs/api/v5/",
        "capabilities": {
            "oauth": "implemented",
            "pin_publish": "implemented_requires_pins_write",
            "native_scheduling": "not_supported_in_this_build",
            "analytics": "implemented_requires_pinterest_ads_or_analytics_access",
            "comments": "not_implemented",
            "webhooks": "not_implemented",
        },
    },
}

ADAPTERS = {
    "youtube": YouTubeAdapter,
    "facebook": MetaAdapter,
    "instagram": MetaAdapter,
    "tiktok": TikTokAdapter,
    "x": XAdapter,
    "pinterest": PinterestAdapter,
}


def ensure_platforms(db: Session) -> list[SocialPlatform]:
    created = False
    platforms = []
    for key, spec in PLATFORM_REGISTRY.items():
        row = db.scalar(select(SocialPlatform).where(SocialPlatform.key == key))
        if not row:
            row = SocialPlatform(
                key=key,
                name=spec["name"],
                capabilities=spec["capabilities"],
                docs_url=spec["docs_url"],
                status="available",
            )
            db.add(row)
            created = True
        platforms.append(row)
    if created:
        db.commit()
        for row in platforms:
            db.refresh(row)
    return platforms


def adapter_for(platform_key: str):
    cls = ADAPTERS.get(platform_key)
    if not cls:
        raise PlatformCapabilityError(f"Unknown platform '{platform_key}'")
    return cls()


class SocialService:
    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------ oauth
    def start_oauth(self, business: Business, platform_key: str, user_id: uuid.UUID) -> dict:
        if platform_key not in ADAPTERS:
            raise PlatformCapabilityError(f"Unknown platform '{platform_key}'")
        adapter = adapter_for(platform_key)
        adapter.require_configured()
        state = create_oauth_state(platform_key, business.id)
        meta: dict = {"oauth_state": state, "connected_by_user_id": str(user_id)}
        if platform_key == "x":
            verifier, challenge = generate_pkce_pair()
            meta["pkce_verifier"] = token_cipher.encrypt(verifier)
            url = adapter.authorize_url(state, challenge)  # type: ignore[attr-defined]
        else:
            url = adapter.authorize_url(state)
        account = SocialAccount(
            business_id=business.id,
            platform_id=ensure_platforms(self.db)[0].id if False else self._platform_id(platform_key),
            platform_key=platform_key,
            account_name="",
            status="awaiting_authorization",
            meta=meta,
        )
        self.db.add(account)
        self.db.commit()
        self.db.refresh(account)
        return {"authorization_url": url, "state": state, "platform": platform_key, "account_id": str(account.id)}

    def _platform_id(self, platform_key: str) -> uuid.UUID:
        ensure_platforms(self.db)
        platform = self.db.scalar(select(SocialPlatform).where(SocialPlatform.key == platform_key))
        if not platform:
            raise PlatformCapabilityError(f"Unknown platform '{platform_key}'")
        return platform.id

    PORTABLE_ACCOUNT_SETTINGS = ("default_privacy", "category_id", "language", "default_playlist")

    def _adopt_previous_accounts(self, account: SocialAccount, external_id: str) -> dict:
        """On reconnect, move unpublished posts and owner settings from older authorizations to this one."""
        carried: dict = {}
        older = self.db.scalars(
            select(SocialAccount).where(
                SocialAccount.business_id == account.business_id,
                SocialAccount.platform_key == account.platform_key,
                SocialAccount.external_id == external_id,
                SocialAccount.id != account.id,
            )
        ).all()
        for previous in older:
            for key in self.PORTABLE_ACCOUNT_SETTINGS:
                if key in (previous.meta or {}):
                    carried[key] = previous.meta[key]
            for target in self.db.scalars(
                select(SocialPostPlatform).where(
                    SocialPostPlatform.social_account_id == previous.id,
                    SocialPostPlatform.status.in_(["pending", "pending_approval", "failed"]),
                )
            ):
                target.social_account_id = account.id
                self.db.add(target)
            if previous.status != "disconnected":
                previous.status = "disconnected"
                previous.error_note = "Replaced by a newer authorization of the same account."
                self.db.add(previous)
        return carried

    def handle_callback(self, platform_key: str, code: str, state: str) -> SocialAccount:
        payload = verify_oauth_state(state)
        if payload.get("platform") != platform_key:
            raise ValidationError("OAuth state does not match the callback platform")
        business_id = uuid.UUID(payload["business_id"])
        business = self.db.get(Business, business_id)
        if not business:
            raise NotFoundError("Business for OAuth state not found")
        pending = [
            row
            for row in self.db.scalars(
                select(SocialAccount).where(
                    SocialAccount.business_id == business_id,
                    SocialAccount.platform_key == platform_key,
                    SocialAccount.status == "awaiting_authorization",
                )
            ).all()
            if (row.meta or {}).get("oauth_state") == state
        ]
        if not pending:
            raise ValidationError("No matching pending authorization found for this OAuth state")
        account = pending[-1]
        adapter = adapter_for(platform_key)

        verifier = ""
        if platform_key == "x":
            encrypted = (account.meta or {}).get("pkce_verifier", "")
            verifier = token_cipher.decrypt(encrypted) if encrypted else ""

        if platform_key == "x":
            tokens = adapter.exchange_code(code, verifier)  # type: ignore[call-arg]
        else:
            tokens = adapter.exchange_code(code)

        access_token = tokens.access_token
        meta = dict(account.meta or {})
        try:
            if platform_key == "youtube":
                channel = adapter.fetch_channel(access_token)  # type: ignore[attr-defined]
                account.account_name = channel["title"]
                account.external_id = channel["channel_id"]
                account.followers = channel["subscriber_count"]
                meta.update(channel)
                existing = self.db.scalar(
                    select(YouTubeChannel).where(YouTubeChannel.channel_id == channel["channel_id"])
                )
                if existing and existing.business_id != business_id:
                    raise ValidationError("This YouTube channel is connected to another business")
                if not existing:
                    existing = YouTubeChannel(
                        business_id=business_id,
                        social_account_id=account.id,
                        channel_id=channel["channel_id"],
                    )
                    self.db.add(existing)
                existing.social_account_id = account.id  # a reconnect replaces the old authorization
                meta.update(self._adopt_previous_accounts(account, channel["channel_id"]))
                existing.title = channel["title"]
                existing.description = channel["description"]
                existing.custom_url = channel["custom_url"]
                existing.subscriber_count = channel["subscriber_count"]
                existing.video_count = channel["video_count"]
                existing.view_count = channel["view_count"]
                existing.status = "connected"
                existing.last_synced_at = datetime.now(timezone.utc)
            elif platform_key == "facebook":
                pages = adapter.list_pages(access_token)  # type: ignore[attr-defined]
                if not pages:
                    raise ValidationError("No Facebook Pages are available for this authorized user")
                page = pages[0]
                access_token = page.get("access_token", access_token)
                account.account_name = page.get("name", "Facebook Page")
                account.external_id = page["id"]
                account.followers = int(page.get("followers_count") or page.get("fan_count") or 0)
                meta.update(
                    {
                        "page_id": page["id"],
                        "available_pages": [
                            {"id": p["id"], "name": p.get("name", "")} for p in pages
                        ],
                        "instagram_business_account": page.get("instagram_business_account"),
                    }
                )
            elif platform_key == "instagram":
                pages = adapter.list_pages(access_token)  # type: ignore[attr-defined]
                target = next((p for p in pages if p.get("instagram_business_account")), None)
                if not target:
                    raise ValidationError(
                        "No Instagram Business account linked to a Facebook Page was found for this authorization"
                    )
                page_token = target.get("access_token", access_token)
                ig = target["instagram_business_account"]
                profile = adapter.fetch_instagram_profile(ig["id"], page_token)  # type: ignore[attr-defined]
                account.account_name = f"@{profile.get('username', ig.get('username', 'instagram'))}"
                account.external_id = ig["id"]
                account.followers = int(profile.get("followers_count") or 0)
                access_token = page_token
                meta.update(
                    {
                        "ig_user_id": ig["id"],
                        "page_id": target["id"],
                        "page_name": target.get("name", ""),
                        "username": profile.get("username", ""),
                    }
                )
            elif platform_key == "tiktok":
                user = adapter.fetch_user(access_token)  # type: ignore[attr-defined]
                account.account_name = user.get("display_name") or "TikTok account"
                account.external_id = user.get("open_id", "")
                account.followers = int(user.get("follower_count") or 0)
                meta.update(
                    {
                        "open_id": user.get("open_id"),
                        "display_name": user.get("display_name"),
                        "default_privacy": "SELF_ONLY",
                        "posting_note": "Public posting requires TikTok Content Posting API approval.",
                    }
                )
            elif platform_key == "x":
                user = adapter.fetch_user(access_token)  # type: ignore[attr-defined]
                account.account_name = f"@{user.get('username', 'x_user')}"
                account.external_id = user.get("id", "")
                account.followers = int((user.get("public_metrics") or {}).get("followers_count") or 0)
                meta.update({"username": user.get("username"), "user_id": user.get("id")})
            elif platform_key == "pinterest":
                user = adapter.fetch_user(access_token)  # type: ignore[attr-defined]
                account.account_name = f"@{user.get('username', 'pinterest')}"
                account.external_id = user.get("username", "")
                account.followers = int(user.get("follower_count") or 0)
                boards = adapter.list_boards(access_token)  # type: ignore[attr-defined]
                meta.update(
                    {
                        "username": user.get("username"),
                        "boards": [{"id": b["id"], "name": b.get("name", "")} for b in boards],
                        "default_board_id": boards[0]["id"] if boards else None,
                    }
                )
            account.status = "connected"
            account.error_note = ""
            account.meta = meta
            store_account_tokens(self.db, account, tokens)
            self.db.add(account)
            self.db.add(
                IntegrationLog(
                    integration_key=platform_key,
                    business_id=business_id,
                    action="oauth_callback",
                    status="connected",
                    message=f"Connected {account.account_name}",
                )
            )
            self._sync_integration_status(platform_key)
            self.db.commit()
            self.db.refresh(account)
            return account
        except Exception as exc:
            account.status = "error"
            account.error_note = str(exc)[:2000]
            self.db.add(account)
            self.db.add(
                IntegrationLog(
                    integration_key=platform_key,
                    business_id=business_id,
                    action="oauth_callback",
                    status="error",
                    message=str(exc)[:2000],
                )
            )
            self.db.commit()
            raise

    def _sync_integration_status(self, platform_key: str) -> None:
        integration = self.db.scalar(select(APIIntegration).where(APIIntegration.key == platform_key))
        if not integration:
            integration = APIIntegration(
                key=platform_key,
                name=PLATFORM_REGISTRY.get(platform_key, {}).get("name", platform_key),
                category="social",
                config={},
            )
            self.db.add(integration)
        connected = self.db.scalar(
            select(SocialAccount).where(
                SocialAccount.platform_key == platform_key, SocialAccount.status == "connected"
            )
        )
        integration.status = "connected" if connected else "awaiting_credentials"
        integration.last_checked_at = datetime.now(timezone.utc)
        self.db.add(integration)

    def refresh_account(self, account: SocialAccount) -> SocialAccount:
        adapter = adapter_for(account.platform_key)
        refresh_token = get_refresh_token(self.db, account)
        if not refresh_token:
            raise IntegrationNotConfiguredError(
                "No refresh token is stored for this account; reconnect required.",
                details={"status": "awaiting_credentials"},
            )
        tokens = adapter.refresh(refresh_token)
        store_account_tokens(self.db, account, tokens)
        account.status = "connected"
        account.error_note = ""
        self.db.add(account)
        self.db.commit()
        return account

    # -------------------------------------------------------------- publishing
    def policy_allows_publishing(self, business: Business, account: SocialAccount) -> tuple[bool, str]:
        policy = business.policy or {}
        autonomy = policy.get("autonomy") or {}
        if not autonomy.get("publishing_enabled", False):
            return False, "Publishing autonomy is disabled in this business policy (owner approval required)."
        allowed_platforms = autonomy.get("publish_platforms")
        if isinstance(allowed_platforms, list) and account.platform_key not in allowed_platforms:
            return False, f"Platform '{account.platform_key}' is not in the policy allowlist."
        require_approval = autonomy.get("require_approval_platforms") or []
        if account.platform_key in require_approval:
            return False, f"Platform '{account.platform_key}' always requires owner approval."
        if account.status != "connected":
            return False, f"Account status is '{account.status}', not connected."
        return True, "Allowed by business policy"

    def publish_post(self, post: SocialPost, *, approved: bool = False) -> dict:
        business = self.db.get(Business, post.business_id)
        if not business:
            raise NotFoundError("Business not found")
        targets = self.db.scalars(
            select(SocialPostPlatform).where(SocialPostPlatform.social_post_id == post.id)
        ).all()
        if not targets:
            raise ValidationError("Social post has no platform targets. Attach at least one connected account.")
        results: list[dict] = []

        if post.content_project_id:
            from app.models.content import ContentProject, ContentReview
            from app.services.content_factory import ContentFactory

            project = self.db.get(ContentProject, post.content_project_id)
            if project:
                factory = ContentFactory(self.db)
                existing = self.db.scalars(
                    select(ContentReview).where(ContentReview.project_id == project.id)
                ).all()
                if not existing:
                    factory.run_qa(business, project, ["quality", "platform_policy", "compliance"])
                factory.assert_publishable(project, targets[0].platform_key)

        needs_approval = False
        approval_reasons: list[str] = []
        for target in targets:
            account = self.db.get(SocialAccount, target.social_account_id)
            if not account or account.business_id != post.business_id:
                target.status = "failed"
                target.error = "Linked account not found for this business"
                results.append({"platform": target.platform_key, "status": "failed", "error": target.error})
                continue
            allowed, reason = self.policy_allows_publishing(business, account)
            if not approved and not allowed:
                needs_approval = True
                approval_reasons.append(f"{target.platform_key}: {reason}")
                target.status = "pending_approval"
                self.db.add(target)
                results.append(
                    {"platform": target.platform_key, "status": "pending_approval", "reason": reason}
                )
                continue
            result = self._dispatch_publish(post, target, account, business)
            results.append(result)

        approval_request = None
        created_approval = False
        if needs_approval:
            approval_request = self.db.scalar(
                select(ApprovalRequest).where(
                    ApprovalRequest.business_id == post.business_id,
                    ApprovalRequest.action_type == "social_publish",
                    ApprovalRequest.status == "pending",
                )
            )
            if not approval_request:
                approval_request = ApprovalRequest(
                    business_id=post.business_id,
                    action_type="social_publish",
                    risk_level="medium",
                    title=f"Approve publishing: {post.title or post.caption[:60]}",
                    description="\n".join(approval_reasons),
                    payload={"social_post_id": str(post.id), "platforms": [r["platform"] for r in results if r["status"] == "pending_approval"]},
                )
                self.db.add(approval_request)
                created_approval = True
            post.status = "pending_approval"
        elif all(r["status"] in {"published", "scheduled"} for r in results):
            post.status = "published" if any(r["status"] == "published" for r in results) else "scheduled"
        elif any(r["status"] == "failed" for r in results):
            post.status = "failed"
        self.db.add(post)
        self.db.commit()
        if created_approval and approval_request:
            record_office_event(
                self.db,
                post.business_id,
                "approval.created",
                agent_id=post.created_by_agent_id,
                payload={
                    "approval_id": str(approval_request.id),
                    "action_type": "social_publish",
                    "risk_level": "medium",
                    "title": approval_request.title,
                },
            )
        if post.status == "published":
            record_office_event(
                self.db,
                post.business_id,
                "publishing.completed",
                agent_id=post.created_by_agent_id,
                payload={
                    "post_id": str(post.id),
                    "platforms": [r["platform"] for r in results if r["status"] == "published"],
                },
            )
        elif post.status == "failed":
            record_office_event(
                self.db,
                post.business_id,
                "publishing.failed",
                agent_id=post.created_by_agent_id,
                payload={
                    "post_id": str(post.id),
                    "errors": [r.get("error", "") for r in results if r["status"] == "failed"][:5],
                },
            )
        return {"post_id": post.id, "status": post.status, "results": results}

    def _dispatch_publish(
        self, post: SocialPost, target: SocialPostPlatform, account: SocialAccount, business: Business
    ) -> dict:
        scheduled_future = bool(post.scheduled_at and post.scheduled_at > datetime.now(timezone.utc))
        job = PublishingJob(
            social_post_id=post.id,
            social_post_platform_id=target.id,
            business_id=business.id,
            status="scheduled" if scheduled_future else "running",
            scheduled_at=post.scheduled_at,
            started_at=None if scheduled_future else datetime.now(timezone.utc),
        )
        self.db.add(job)
        self.db.flush()
        target.status = "scheduled" if scheduled_future else "publishing"
        self.db.add(target)
        if scheduled_future:
            self.db.add(
                PublishingLog(
                    publishing_job_id=job.id,
                    message="Publish deferred to scheduled time by internal queue.",
                    response={"scheduled_at": post.scheduled_at.isoformat()},
                )
            )
            self.db.commit()
            return {"platform": target.platform_key, "status": "scheduled", "job_id": str(job.id)}
        return self._run_job(job, post, target, account, business)

    def _upload_project_thumbnail(self, adapter, access_token: str, video_id: str, project_id) -> str:
        """Attach the project's latest thumbnail; never fails the upload itself."""
        from app.models.content import ContentAsset
        from app.services.content_factory import _local_path_from_url
        from app.services.storage import get_storage

        thumbnail = self.db.scalar(
            select(ContentAsset)
            .where(ContentAsset.project_id == project_id, ContentAsset.asset_type == "thumbnail")
            .order_by(ContentAsset.created_at.desc())
        )
        if not thumbnail:
            return "none"
        try:
            adapter.set_thumbnail(access_token, video_id, _local_path_from_url(get_storage(), thumbnail.storage_url))
            return "uploaded"
        except Exception as exc:  # e.g. channel not phone-verified yet
            return f"failed: {str(exc)[:300]}"

    def _run_job(
        self,
        job: PublishingJob,
        post: SocialPost,
        target: SocialPostPlatform,
        account: SocialAccount,
        business: Business,
    ) -> dict:
        adapter = adapter_for(account.platform_key)
        job.attempts += 1
        job.status = "running"
        job.started_at = datetime.now(timezone.utc)
        try:
            access_token = get_access_token(self.db, account)
            external_id = ""
            extra: dict = {}
            if account.platform_key == "youtube":
                video_path, temp_created = self._resolve_local_media(post.media_urls, expected="video")
                metadata = (post.media_urls_meta if hasattr(post, "media_urls_meta") else {}) or {}
                result = adapter.upload_video(  # type: ignore[attr-defined]
                    access_token,
                    file_path=video_path,
                    title=post.title or "Untitled video",
                    description=post.caption,
                    tags=post.hashtags,
                    privacy_status=(account.meta or {}).get("default_privacy", "private"),
                    publish_at=post.scheduled_at,
                    category_id=str((account.meta or {}).get("category_id") or "22"),
                    language=(account.meta or {}).get("language") or None,
                )
                external_id = result["video_id"]
                if external_id and post.content_project_id:
                    extra["thumbnail"] = self._upload_project_thumbnail(
                        adapter, access_token, external_id, post.content_project_id
                    )
                playlist_title = (account.meta or {}).get("default_playlist")
                if external_id and playlist_title:
                    try:
                        playlist_id = adapter.find_or_create_playlist(access_token, playlist_title)
                        extra["playlist"] = adapter.add_to_playlist(access_token, playlist_id, external_id)
                    except Exception as exc:  # needs the manage scope; never fail the upload over it
                        extra["playlist"] = f"failed: {str(exc)[:300]}"
                channel = self.db.scalar(
                    select(YouTubeChannel).where(YouTubeChannel.social_account_id == account.id)
                )
                if channel and external_id:
                    self.db.add(
                        YouTubeVideo(
                            channel_id=channel.id,
                            business_id=business.id,
                            content_project_id=post.content_project_id,
                            video_id=external_id,
                            title=post.title or "",
                            description=post.caption,
                            tags=post.hashtags,
                            status="uploaded",
                            privacy=(account.meta or {}).get("default_privacy", "private"),
                            publish_at=post.scheduled_at,
                            uploaded_at=datetime.now(timezone.utc),
                        )
                    )
            elif account.platform_key == "facebook":
                page_id = (account.meta or {}).get("page_id") or account.external_id
                if post.media_urls:
                    media_url = self._public_media_url(post.media_urls[0])
                    result = adapter.publish_facebook_photo(  # type: ignore[attr-defined]
                        page_id, access_token, media_url, post.caption, post.scheduled_at
                    ) if hasattr(adapter, "publish_facebook_photo") else adapter.publish_facebook_post(
                        page_id, access_token, post.caption, scheduled_at=post.scheduled_at
                    )
                else:
                    result = adapter.publish_facebook_post(  # type: ignore[attr-defined]
                        page_id, access_token, post.caption, scheduled_at=post.scheduled_at
                    )
                external_id = result.get("id", "")
                if post.scheduled_at:
                    extra["native_schedule"] = True
            elif account.platform_key == "instagram":
                ig_user_id = (account.meta or {}).get("ig_user_id") or account.external_id
                if not post.media_urls:
                    raise PlatformCapabilityError("Instagram publishing requires a publicly reachable media URL.")
                media_url = self._public_media_url(post.media_urls[0])
                media_type = "REELS" if media_url.lower().endswith((".mp4", ".mov")) else "IMAGE"
                creation_id = adapter.create_instagram_container(  # type: ignore[attr-defined]
                    ig_user_id, access_token, post.caption, media_url, media_type
                )
                result = adapter.publish_instagram_container(ig_user_id, access_token, creation_id)  # type: ignore[attr-defined]
                external_id = result.get("id", "")
            elif account.platform_key == "tiktok":
                video_path, _ = self._resolve_local_media(post.media_urls, expected="video")
                privacy = (account.meta or {}).get("default_privacy", "SELF_ONLY")
                result = adapter.publish_video(  # type: ignore[attr-defined]
                    access_token, file_path=video_path, title=post.caption[:2200], privacy_level=privacy
                )
                external_id = result.get("publish_id", "")
                extra["publish_status"] = result.get("status")
            elif account.platform_key == "x":
                text = post.caption
                if post.hashtags:
                    tags = " ".join(f"#{tag.lstrip('#')}" for tag in post.hashtags)
                    text = f"{text}\n\n{tags}"
                result = adapter.create_post(access_token, text)  # type: ignore[attr-defined]
                external_id = result.get("id", "")
            elif account.platform_key == "pinterest":
                board_id = (account.meta or {}).get("default_board_id")
                if not board_id:
                    raise PlatformCapabilityError(
                        "No Pinterest board is configured for this account. Add boards to the account first."
                    )
                if not post.media_urls:
                    raise PlatformCapabilityError("Pinterest pins require a publicly reachable image URL.")
                result = adapter.create_pin(  # type: ignore[attr-defined]
                    access_token,
                    board_id=board_id,
                    title=post.title or post.caption[:100],
                    description=post.caption,
                    image_url=self._public_media_url(post.media_urls[0]),
                )
                external_id = result.get("id", "")
            else:
                raise PlatformCapabilityError(f"Publishing not implemented for {account.platform_key}")

            target.external_post_id = external_id
            target.status = "published"
            target.published_at = datetime.now(timezone.utc)
            target.error = ""
            job.status = "completed"
            job.finished_at = datetime.now(timezone.utc)
            self.db.add_all([target, job])
            self.db.add(
                PublishingLog(
                    publishing_job_id=job.id,
                    message="Published successfully",
                    response={"external_id": external_id, **extra},
                )
            )
            agent = resolve_agent(self.db, business.id, f"{account.platform_key}_manager")
            if agent:
                self.db.add(
                    AgentExecutionLog(
                        agent_id=agent.id,
                        business_id=business.id,
                        step="publish",
                        status="success",
                        input_summary=post.caption[:2000],
                        output_summary=f"Published {account.platform_key} post {external_id}",
                        meta={"platform": account.platform_key, "external_id": external_id},
                    )
                )
            self.db.commit()
            return {"platform": account.platform_key, "status": "published", "external_id": external_id}
        except Exception as exc:
            target.status = "failed"
            target.error = str(exc)[:2000]
            job.status = "failed"
            job.error = str(exc)[:2000]
            job.finished_at = datetime.now(timezone.utc)
            self.db.add_all([target, job])
            self.db.add(
                PublishingLog(
                    publishing_job_id=job.id,
                    level="error",
                    message="Publishing failed",
                    response={"error": str(exc)[:1500]},
                )
            )
            self.db.add(
                Notification(
                    business_id=business.id,
                    severity="error",
                    title=f"Publishing failed on {account.platform_key}",
                    message=str(exc)[:1500],
                    meta={"social_post_id": str(post.id), "job_id": str(job.id)},
                    created_at=datetime.now(timezone.utc),
                )
            )
            self.db.commit()
            return {"platform": account.platform_key, "status": "failed", "error": str(exc)[:500]}

    def run_due_scheduled_jobs(self, limit: int = 20) -> list[dict]:
        due = self.db.scalars(
            select(PublishingJob)
            .where(
                PublishingJob.status == "scheduled",
                PublishingJob.scheduled_at.isnot(None),
                PublishingJob.scheduled_at <= datetime.now(timezone.utc),
            )
            .limit(limit)
        ).all()
        outputs = []
        for job in due:
            post = self.db.get(SocialPost, job.social_post_id)
            target = self.db.get(SocialPostPlatform, job.social_post_platform_id)
            if not post or not target:
                job.status = "failed"
                job.error = "Post or target missing"
                self.db.add(job)
                self.db.commit()
                continue
            account = self.db.get(SocialAccount, target.social_account_id)
            business = self.db.get(Business, job.business_id)
            if not account or not business:
                job.status = "failed"
                job.error = "Account or business missing"
                self.db.add(job)
                self.db.commit()
                continue
            outputs.append(self._run_job(job, post, target, account, business))
        return outputs

    # ------------------------------------------------------------------- media
    def _resolve_local_media(self, media_urls: list, expected: str = "any") -> tuple[Path, bool]:
        if not media_urls:
            raise PlatformCapabilityError(f"{expected.title()} media is required for this platform.")
        storage = get_storage()
        url = str(media_urls[0])
        if url.startswith("/media/"):
            path = storage.root / url[len("/media/") :]
            if not path.exists():
                raise PlatformCapabilityError("Stored media file is missing on disk.")
            return path, False
        if url.startswith("http://") or url.startswith("https://"):
            with httpx.Client(timeout=180) as client:
                response = client.get(url)
            if response.status_code >= 400:
                raise ExternalServiceError(f"Failed to download media for upload: HTTP {response.status_code}")
            suffix = Path(url.split("?")[0]).suffix or ".mp4"
            temp = Path(tempfile.gettempdir()) / f"karyawan-media-{uuid.uuid4().hex[:8]}{suffix}"
            temp.write_bytes(response.content)
            return temp, True
        raise PlatformCapabilityError("Unsupported media URL format.")

    def _public_media_url(self, url: str) -> str:
        if url.startswith("http://") or url.startswith("https://"):
            return url
        base = settings.app_base_url.rstrip("/")
        if "localhost" in base or "127.0.0.1" in base:
            raise IntegrationNotConfiguredError(
                "This platform must fetch media from a public URL, but APP_BASE_URL points to localhost. "
                "Configure a public APP_BASE_URL and public media storage before publishing.",
                details={"status": "media_not_public"},
            )
        return f"{base}{url}"

    # ---------------------------------------------------------------- analytics
    def sync_account_analytics(self, account: SocialAccount) -> dict:
        if account.platform_key == "youtube":
            from app.services.youtube import YouTubeService

            return YouTubeService(self.db).sync_channel(account)
        if account.status != "connected":
            raise IntegrationNotConfiguredError("Account is not connected.")
        access_token = get_access_token(self.db, account)
        adapter = adapter_for(account.platform_key)
        snapshot = SocialAnalytics(
            social_account_id=account.id,
            business_id=account.business_id,
            platform_key=account.platform_key,
            period_date=datetime.now(timezone.utc),
            raw={},
        )
        if account.platform_key == "x":
            user = adapter.fetch_user(access_token)  # type: ignore[attr-defined]
            followers = int((user.get("public_metrics") or {}).get("followers_count") or 0)
            account.followers = followers
            account.account_name = f"@{user.get('username', 'x_user')}"
            snapshot.followers = followers
            snapshot.raw = {"public_metrics": user.get("public_metrics") or {}}
        elif account.platform_key == "tiktok":
            user = adapter.fetch_user(access_token)  # type: ignore[attr-defined]
            followers = int(user.get("follower_count") or 0)
            account.followers = followers
            account.account_name = user.get("display_name") or account.account_name
            snapshot.followers = followers
            snapshot.likes = int(user.get("likes_count") or 0)
            snapshot.raw = {"user": user}
        elif account.platform_key == "pinterest":
            user = adapter.fetch_user(access_token)  # type: ignore[attr-defined]
            followers = int(user.get("follower_count") or 0)
            account.followers = followers
            snapshot.followers = followers
            snapshot.raw = {"user": user}
        elif account.platform_key in {"facebook", "instagram"}:
            if account.platform_key == "instagram":
                ig_user_id = (account.meta or {}).get("ig_user_id") or account.external_id
                insights = adapter.instagram_insights(ig_user_id, access_token)  # type: ignore[attr-defined]
                profile = adapter.fetch_instagram_profile(ig_user_id, access_token)  # type: ignore[attr-defined]
                account.followers = int(profile.get("followers_count") or 0)
                snapshot.followers = account.followers
                raw = insights
            else:
                page_id = (account.meta or {}).get("page_id") or account.external_id
                insights = adapter.page_insights(page_id, access_token)  # type: ignore[attr-defined]
                snapshot.followers = account.followers
                raw = insights
            snapshot.raw = raw
        else:
            raise PlatformCapabilityError(f"Analytics sync not implemented for {account.platform_key}")
        account.last_synced_at = datetime.now(timezone.utc)
        self.db.add_all([account, snapshot])
        self.db.commit()
        return {"platform": account.platform_key, "followers": account.followers, "status": "synced"}

    def sync_all_accounts(self, business_id: uuid.UUID) -> list[dict]:
        accounts = self.db.scalars(
            select(SocialAccount).where(
                SocialAccount.business_id == business_id, SocialAccount.status == "connected"
            )
        ).all()
        results = []
        for account in accounts:
            try:
                results.append(self.sync_account_analytics(account))
            except Exception as exc:
                results.append({"platform": account.platform_key, "status": "error", "error": str(exc)[:300]})
        return results
