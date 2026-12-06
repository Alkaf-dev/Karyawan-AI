from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app.core.config import settings
from app.core.deps import CurrentUser, DB, PaginationDep, require_business_access
from app.core.errors import AppError, NotFoundError, ValidationError
from app.models.social import (
    PublishingJob,
    SocialAccount,
    SocialAnalytics,
    SocialPlatform,
    SocialPost,
    SocialPostPlatform,
)
from app.schemas.common import MessageResponse
from app.schemas.social import (
    AccountOut,
    AnalyticsOut,
    ConnectStartOut,
    PlatformOut,
    PostCreate,
    PostOut,
    PostPlatformOut,
    PublishOut,
)
from app.services.audit import record_audit
from app.services.social import SocialService, ensure_platforms

router = APIRouter(tags=["social"])


def _account(db, user, account_id: uuid.UUID) -> SocialAccount:
    account = db.get(SocialAccount, account_id)
    if not account:
        raise NotFoundError("Social account not found")
    require_business_access(db, user, account.business_id)
    return account


def _post(db, user, post_id: uuid.UUID, minimum_role: str = "viewer") -> SocialPost:
    post = db.get(SocialPost, post_id)
    if not post:
        raise NotFoundError("Social post not found")
    require_business_access(db, user, post.business_id, minimum_role=minimum_role)
    return post


@router.get("/social/platforms", response_model=list[PlatformOut])
def list_platforms(db: DB, user: CurrentUser):
    return ensure_platforms(db)


@router.get("/businesses/{business_id}/social/accounts", response_model=list[AccountOut])
def list_accounts(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id)
    return db.scalars(
        select(SocialAccount)
        .where(SocialAccount.business_id == business_id)
        .order_by(SocialAccount.created_at.desc())
    ).all()


@router.post(
    "/businesses/{business_id}/social/connect/{platform_key}",
    response_model=ConnectStartOut,
)
def start_connect(business_id: uuid.UUID, platform_key: str, db: DB, user: CurrentUser):
    business = require_business_access(db, user, business_id, minimum_role="admin")
    result = SocialService(db).start_oauth(business, platform_key, user.id)
    record_audit(
        db,
        action="social.oauth_started",
        user_id=user.id,
        business_id=business_id,
        entity_type="social_account",
        entity_id=result["account_id"],
        details={"platform": platform_key},
        commit=True,
    )
    return ConnectStartOut(
        authorization_url=result["authorization_url"], state=result["state"], platform=platform_key
    )


@router.get("/integrations/{platform_key}/callback", include_in_schema=False)
def oauth_callback(platform_key: str, code: str, state: str, db: DB):
    redirect_base = f"{settings.app_frontend_url.rstrip('/')}/settings/integrations"
    try:
        account = SocialService(db).handle_callback(platform_key, code, state)
        return RedirectResponse(
            url=f"{redirect_base}?platform={platform_key}&status=connected&account={account.id}",
            status_code=302,
        )
    except AppError as exc:
        from urllib.parse import quote

        return RedirectResponse(
            url=f"{redirect_base}?platform={platform_key}&status=error&message={quote(exc.message[:300])}",
            status_code=302,
        )
    except Exception as exc:  # pragma: no cover - network/provider errors
        from urllib.parse import quote

        return RedirectResponse(
            url=(
                f"{redirect_base}?platform={platform_key}&status=error"
                f"&message={quote(str(exc)[:300])}"
            ),
            status_code=302,
        )


@router.get("/social/accounts/{account_id}", response_model=AccountOut)
def get_account(account_id: uuid.UUID, db: DB, user: CurrentUser):
    return _account(db, user, account_id)


@router.post("/social/accounts/{account_id}/refresh", response_model=AccountOut)
def refresh_account(account_id: uuid.UUID, db: DB, user: CurrentUser):
    account = _account(db, user, account_id)
    require_business_access(db, user, account.business_id, minimum_role="manager")
    return SocialService(db).refresh_account(account)


@router.post("/social/accounts/{account_id}/sync-analytics")
def sync_account_analytics(account_id: uuid.UUID, db: DB, user: CurrentUser):
    account = _account(db, user, account_id)
    require_business_access(db, user, account.business_id, minimum_role="manager")
    return SocialService(db).sync_account_analytics(account)


@router.post("/businesses/{business_id}/social/sync-analytics")
def sync_all_analytics(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    return {"results": SocialService(db).sync_all_accounts(business_id)}


@router.delete("/social/accounts/{account_id}", status_code=204)
def disconnect_account(account_id: uuid.UUID, db: DB, user: CurrentUser):
    from app.models.social import SocialAccountToken

    account = _account(db, user, account_id)
    require_business_access(db, user, account.business_id, minimum_role="admin")
    token = db.scalar(
        select(SocialAccountToken).where(SocialAccountToken.social_account_id == account.id)
    )
    if token:
        db.delete(token)
    account.status = "disconnected"
    account.error_note = (
        "Disconnected by owner. Your posts are kept; platform data (channel/video statistics) "
        "is deleted within 30 days unless you reconnect."
    )
    db.add(account)
    record_audit(
        db,
        action="social.account_disconnected",
        user_id=user.id,
        business_id=account.business_id,
        entity_type="social_account",
        entity_id=str(account_id),
        commit=True,
    )
    return Response(status_code=204)


@router.get("/businesses/{business_id}/social/posts", response_model=list[PostOut])
def list_posts(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    status_filter: str | None = None,
):
    require_business_access(db, user, business_id)
    query = select(SocialPost).where(SocialPost.business_id == business_id)
    if status_filter:
        query = query.where(SocialPost.status == status_filter)
    return db.scalars(
        query.order_by(SocialPost.created_at.desc()).offset(pagination.offset).limit(pagination.limit)
    ).all()


@router.post("/businesses/{business_id}/social/posts", response_model=PostOut, status_code=201)
def create_post(business_id: uuid.UUID, payload: PostCreate, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    accounts = db.scalars(
        select(SocialAccount).where(SocialAccount.id.in_(payload.social_account_ids))
    ).all()
    if len(accounts) != len(set(payload.social_account_ids)):
        raise ValidationError("One or more social accounts were not found")
    for account in accounts:
        if account.business_id != business_id:
            raise ValidationError("A social account belongs to another business")
    post = SocialPost(
        business_id=business_id,
        content_project_id=payload.content_project_id,
        title=payload.title,
        caption=payload.caption,
        hashtags=payload.hashtags,
        media_urls=payload.media_urls,
        scheduled_at=payload.scheduled_at,
        status="draft",
    )
    db.add(post)
    db.flush()
    for account in accounts:
        db.add(
            SocialPostPlatform(
                social_post_id=post.id,
                social_account_id=account.id,
                platform_key=account.platform_key,
                status="pending",
            )
        )
    db.commit()
    db.refresh(post)
    return post


@router.get("/social/posts/{post_id}")
def get_post(post_id: uuid.UUID, db: DB, user: CurrentUser):
    post = _post(db, user, post_id)
    targets = db.scalars(
        select(SocialPostPlatform).where(SocialPostPlatform.social_post_id == post.id)
    ).all()
    return {
        "post": PostOut.model_validate(post),
        "targets": [PostPlatformOut.model_validate(target) for target in targets],
    }


@router.post("/social/posts/{post_id}/publish", response_model=PublishOut)
def publish_post(post_id: uuid.UUID, db: DB, user: CurrentUser):
    post = _post(db, user, post_id, minimum_role="manager")
    result = SocialService(db).publish_post(post)
    record_audit(
        db,
        action="social.publish_requested",
        user_id=user.id,
        business_id=post.business_id,
        entity_type="social_post",
        entity_id=str(post.id),
        details={"status": result["status"]},
        commit=True,
    )
    db.refresh(post)
    return PublishOut(post_id=post.id, status=result["status"], results=result["results"])


@router.delete("/social/posts/{post_id}", status_code=204)
def delete_post(post_id: uuid.UUID, db: DB, user: CurrentUser):
    post = _post(db, user, post_id, minimum_role="manager")
    if post.status in {"published", "publishing"}:
        raise ValidationError("Published posts cannot be deleted from this build")
    db.delete(post)
    db.commit()
    return Response(status_code=204)


@router.get("/businesses/{business_id}/social/analytics", response_model=list[AnalyticsOut])
def list_analytics(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    platform_key: str | None = None,
    days: int = 90,
):
    require_business_access(db, user, business_id)
    since = datetime.now(timezone.utc) - timedelta(days=max(1, min(days, 365)))
    query = select(SocialAnalytics).where(
        SocialAnalytics.business_id == business_id, SocialAnalytics.period_date >= since
    )
    if platform_key:
        query = query.where(SocialAnalytics.platform_key == platform_key)
    return db.scalars(
        query.order_by(SocialAnalytics.period_date.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    ).all()


@router.get("/businesses/{business_id}/publishing-jobs")
def list_publishing_jobs(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    status_filter: str | None = None,
):
    require_business_access(db, user, business_id)
    query = select(PublishingJob).where(PublishingJob.business_id == business_id)
    if status_filter:
        query = query.where(PublishingJob.status == status_filter)
    rows = db.scalars(
        query.order_by(PublishingJob.scheduled_at.desc().nullslast())
        .offset(pagination.offset)
        .limit(pagination.limit)
    ).all()
    return [
        {
            "id": row.id,
            "social_post_id": row.social_post_id,
            "status": row.status,
            "attempts": row.attempts,
            "error": row.error,
            "scheduled_at": row.scheduled_at,
            "started_at": row.started_at,
            "finished_at": row.finished_at,
        }
        for row in rows
    ]
