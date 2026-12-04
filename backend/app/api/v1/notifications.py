from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter
from sqlalchemy import or_, select

from app.core.deps import CurrentUser, DB, PaginationDep, member_role
from app.core.errors import NotFoundError, PermissionDeniedError
from app.models.business import Business, BusinessMember
from app.models.user import Notification
from app.schemas.common import NotificationOut

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _accessible_business_ids(db, user) -> set[uuid.UUID]:
    owned = set(db.scalars(select(Business.id).where(Business.owner_id == user.id)).all())
    member = set(db.scalars(select(BusinessMember.business_id).where(BusinessMember.user_id == user.id)).all())
    ids = owned | member
    if user.is_superuser:
        ids = set(db.scalars(select(Business.id)).all())
    return ids


@router.get("", response_model=list[NotificationOut])
def list_notifications(
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    unread_only: bool = False,
):
    business_ids = _accessible_business_ids(db, user)
    conditions = [Notification.user_id == user.id]
    if business_ids:
        conditions.append(Notification.business_id.in_(business_ids))
    query = select(Notification).where(or_(*conditions))
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    return db.scalars(
        query.order_by(Notification.created_at.desc()).offset(pagination.offset).limit(pagination.limit)
    ).all()


@router.get("/unread-count")
def unread_count(db: DB, user: CurrentUser):
    business_ids = _accessible_business_ids(db, user)
    conditions = [Notification.user_id == user.id]
    if business_ids:
        conditions.append(Notification.business_id.in_(business_ids))
    rows = db.scalars(
        select(Notification).where(or_(*conditions), Notification.read_at.is_(None))
    ).all()
    return {"unread": len(rows)}


@router.post("/{notification_id}/read", response_model=NotificationOut)
def mark_read(notification_id: uuid.UUID, db: DB, user: CurrentUser):
    notification = db.get(Notification, notification_id)
    if not notification:
        raise NotFoundError("Notification not found")
    if notification.user_id != user.id:
        business = db.get(Business, notification.business_id) if notification.business_id else None
        if not user.is_superuser and (not business or member_role(db, user, business) is None):
            raise PermissionDeniedError("Notification does not belong to you")
    notification.read_at = datetime.now(timezone.utc)
    db.add(notification)
    db.commit()
    db.refresh(notification)
    return notification


@router.post("/read-all")
def mark_all_read(db: DB, user: CurrentUser):
    business_ids = _accessible_business_ids(db, user)
    conditions = [Notification.user_id == user.id]
    if business_ids:
        conditions.append(Notification.business_id.in_(business_ids))
    rows = db.scalars(
        select(Notification).where(or_(*conditions), Notification.read_at.is_(None))
    ).all()
    now = datetime.now(timezone.utc)
    for row in rows:
        row.read_at = now
        db.add(row)
    db.commit()
    return {"marked_read": len(rows)}
