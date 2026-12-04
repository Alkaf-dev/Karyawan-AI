from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.user import AuditLog, Notification


def record_audit(
    db: Session,
    *,
    action: str,
    user_id: uuid.UUID | None = None,
    business_id: uuid.UUID | None = None,
    entity_type: str = "",
    entity_id: str = "",
    details: dict | None = None,
    ip_address: str = "",
    commit: bool = False,
) -> AuditLog:
    log = AuditLog(
        action=action,
        user_id=user_id,
        business_id=business_id,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details or {},
        ip_address=ip_address,
        created_at=datetime.now(timezone.utc),
    )
    db.add(log)
    if commit:
        db.commit()
    return log


def notify(
    db: Session,
    *,
    title: str,
    message: str = "",
    severity: str = "info",
    business_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    meta: dict | None = None,
    commit: bool = False,
) -> Notification:
    notification = Notification(
        title=title,
        message=message,
        severity=severity,
        business_id=business_id,
        user_id=user_id,
        meta=meta or {},
        created_at=datetime.now(timezone.utc),
    )
    db.add(notification)
    if commit:
        db.commit()
    return notification
