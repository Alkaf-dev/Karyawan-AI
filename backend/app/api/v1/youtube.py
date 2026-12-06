from __future__ import annotations

import uuid

from fastapi import APIRouter
from sqlalchemy import select

from app.core.deps import CurrentUser, DB, PaginationDep, require_business_access
from app.core.errors import NotFoundError, ValidationError
from app.models.content import ContentProject
from app.models.youtube import (
    YouTubeChannel,
    YouTubeMonetizationStatus,
    YouTubeVideo,
    YouTubeVideoAnalytics,
)
from app.schemas.youtube import (
    ChannelOut,
    ChannelProfileRequest,
    MonetizationStatusOut,
    PlaylistAddRequest,
    UploadFromProjectRequest,
    UploadResult,
    VideoAnalyticsOut,
    VideoOut,
    VideoUpdateRequest,
)
from app.services.audit import record_audit
from app.services.youtube import YouTubeService, YPP_REFERENCE

router = APIRouter(tags=["youtube"])


def _channel(db, user, channel_id: uuid.UUID, minimum_role: str = "viewer") -> YouTubeChannel:
    channel = db.get(YouTubeChannel, channel_id)
    if not channel:
        raise NotFoundError("YouTube channel not found")
    require_business_access(db, user, channel.business_id, minimum_role=minimum_role)
    return channel


@router.get("/businesses/{business_id}/youtube/channels", response_model=list[ChannelOut])
def list_channels(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id)
    return db.scalars(
        select(YouTubeChannel)
        .where(YouTubeChannel.business_id == business_id)
        .order_by(YouTubeChannel.created_at.desc())
    ).all()


@router.get("/youtube/channels/{channel_id}", response_model=ChannelOut)
def get_channel(channel_id: uuid.UUID, db: DB, user: CurrentUser):
    return _channel(db, user, channel_id)


@router.post("/youtube/channels/{channel_id}/sync")
def sync_channel(channel_id: uuid.UUID, db: DB, user: CurrentUser):
    channel = _channel(db, user, channel_id, minimum_role="manager")
    youtube = YouTubeService(db)
    account = youtube._account_for_channel(channel)
    return YouTubeService(db).sync_channel(account)


@router.get("/businesses/{business_id}/youtube/monetization", response_model=list[MonetizationStatusOut])
def list_monetization_status(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
):
    require_business_access(db, user, business_id)
    return db.scalars(
        select(YouTubeMonetizationStatus)
        .where(YouTubeMonetizationStatus.business_id == business_id)
        .order_by(YouTubeMonetizationStatus.captured_at.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    ).all()


@router.get("/youtube/channels/{channel_id}/monetization")
def latest_monetization(channel_id: uuid.UUID, db: DB, user: CurrentUser):
    channel = _channel(db, user, channel_id)
    latest = db.scalar(
        select(YouTubeMonetizationStatus)
        .where(YouTubeMonetizationStatus.channel_id == channel.id)
        .order_by(YouTubeMonetizationStatus.captured_at.desc())
    )
    return {
        "latest": MonetizationStatusOut.model_validate(latest) if latest else None,
        "reference": YPP_REFERENCE,
        "disclaimer": (
            "Figures are calculated from authorized analytics against a reference snapshot. "
            "YouTube alone decides monetization eligibility."
        ),
    }


@router.post("/youtube/channels/{channel_id}/monetization/refresh", response_model=MonetizationStatusOut)
def refresh_monetization(channel_id: uuid.UUID, db: DB, user: CurrentUser):
    channel = _channel(db, user, channel_id, minimum_role="manager")
    return YouTubeService(db).monetization_readiness(channel)


@router.get("/businesses/{business_id}/youtube/videos", response_model=list[VideoOut])
def list_videos(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    channel_id: uuid.UUID | None = None,
    status_filter: str | None = None,
):
    require_business_access(db, user, business_id)
    query = select(YouTubeVideo).where(YouTubeVideo.business_id == business_id)
    if channel_id:
        query = query.where(YouTubeVideo.channel_id == channel_id)
    if status_filter:
        query = query.where(YouTubeVideo.status == status_filter)
    return db.scalars(
        query.order_by(YouTubeVideo.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    ).all()


@router.get("/youtube/videos/{video_id}/analytics", response_model=list[VideoAnalyticsOut])
def video_analytics(
    video_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
):
    video = db.get(YouTubeVideo, video_id)
    if not video:
        raise NotFoundError("YouTube video not found")
    require_business_access(db, user, video.business_id)
    return db.scalars(
        select(YouTubeVideoAnalytics)
        .where(YouTubeVideoAnalytics.youtube_video_id == video.id)
        .order_by(YouTubeVideoAnalytics.captured_at.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    ).all()


@router.post("/businesses/{business_id}/youtube/upload", response_model=UploadResult)
def upload_from_project(
    business_id: uuid.UUID,
    payload: UploadFromProjectRequest,
    db: DB,
    user: CurrentUser,
):
    require_business_access(db, user, business_id, minimum_role="manager")
    channel = _channel(db, user, payload.channel_id, minimum_role="manager")
    if channel.business_id != business_id:
        raise ValidationError("Channel does not belong to this business")
    project = db.get(ContentProject, payload.project_id)
    if not project or project.business_id != business_id:
        raise NotFoundError("Content project not found for this business")
    result = YouTubeService(db).upload_from_project(
        channel,
        project,
        title=payload.title,
        description=payload.description,
        tags=payload.tags,
        privacy=payload.privacy,
        publish_at=payload.publish_at,
    )
    record_audit(
        db,
        action="youtube.upload_requested",
        user_id=user.id,
        business_id=business_id,
        entity_type="content_project",
        entity_id=str(project.id),
        details={"status": result["status"]},
        commit=True,
    )
    return UploadResult(
        post_id=result["post_id"],
        status=result["status"],
        results=result["results"],
        note=(
            "Upload follows the business publishing policy. If autonomy is disabled or the platform "
            "requires approval, an approval request is created instead of uploading."
        ),
    )


def _video(db, user, video_id: uuid.UUID, minimum_role: str = "manager") -> YouTubeVideo:
    video = db.get(YouTubeVideo, video_id)
    if not video:
        raise NotFoundError("YouTube video not found")
    require_business_access(db, user, video.business_id, minimum_role=minimum_role)
    return video


@router.patch("/youtube/videos/{video_id}", response_model=VideoOut)
def update_video(video_id: uuid.UUID, payload: VideoUpdateRequest, db: DB, user: CurrentUser):
    """Edit title/description/tags and/or change visibility (public, unlisted, private, scheduled)."""
    video = _video(db, user, video_id)
    service = YouTubeService(db)
    if payload.title is not None or payload.description is not None or payload.tags is not None:
        video = service.update_video_metadata(
            video, title=payload.title, description=payload.description, tags=payload.tags
        )
    if payload.privacy is not None or payload.publish_at is not None:
        video = service.set_video_privacy(video, payload.privacy or "private", payload.publish_at)
    record_audit(
        db,
        action="youtube.video_updated",
        user_id=user.id,
        business_id=video.business_id,
        entity_type="youtube_video",
        entity_id=video.video_id,
        details=payload.model_dump(mode="json", exclude_none=True, exclude={"description"}),
        commit=True,
    )
    return video


@router.post("/youtube/videos/{video_id}/playlist")
def add_video_to_playlist(video_id: uuid.UUID, payload: PlaylistAddRequest, db: DB, user: CurrentUser):
    video = _video(db, user, video_id)
    return YouTubeService(db).add_video_to_playlist(video, payload.playlist_title, payload.description)


@router.patch("/youtube/channels/{channel_id}/profile")
def update_channel_profile(channel_id: uuid.UUID, payload: ChannelProfileRequest, db: DB, user: CurrentUser):
    channel = _channel(db, user, channel_id, minimum_role="admin")
    result = YouTubeService(db).update_channel_profile(
        channel, description=payload.description, keywords=payload.keywords
    )
    record_audit(
        db,
        action="youtube.channel_profile_updated",
        user_id=user.id,
        business_id=channel.business_id,
        entity_type="youtube_channel",
        entity_id=channel.channel_id,
        details={"description": payload.description is not None, "keywords": payload.keywords is not None},
        commit=True,
    )
    return result
