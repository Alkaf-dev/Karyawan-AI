from __future__ import annotations

import uuid
from typing import Annotated

import jwt
from fastapi import Depends, Header, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AuthenticationError, NotFoundError, PermissionDeniedError
from app.core.security import decode_token
from app.models.business import Business, BusinessMember
from app.models.user import User

DB = Annotated[Session, Depends(get_db)]

_BUSINESS_ROLE_RANK = {"viewer": 1, "manager": 2, "admin": 3, "owner": 4}


def get_current_user(
    db: DB,
    authorization: Annotated[str | None, Header()] = None,
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthenticationError("Missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = decode_token(token, expected_type="access")
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid token") from exc

    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError) as exc:
        raise AuthenticationError("Invalid token subject") from exc

    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise AuthenticationError("User inactive or missing")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_superuser(user: CurrentUser) -> User:
    if not user.is_superuser:
        raise PermissionDeniedError("Superuser privileges required")
    return user


def member_role(db: Session, user: User, business: Business) -> str | None:
    if user.is_superuser or business.owner_id == user.id:
        return "owner"
    membership = db.scalar(
        select(BusinessMember).where(
            BusinessMember.business_id == business.id, BusinessMember.user_id == user.id
        )
    )
    return membership.member_role if membership else None


def user_can_access_business(db: Session, user: User, business_id: uuid.UUID) -> bool:
    business = db.get(Business, business_id)
    return business is not None and member_role(db, user, business) is not None


def require_business_access(
    db: Session, user: User, business_id: uuid.UUID, minimum_role: str = "viewer"
) -> Business:
    business = db.get(Business, business_id)
    if not business or business.deleted_at is not None:
        raise NotFoundError("Business not found")
    role = member_role(db, user, business)
    if role is None:
        # Deliberately indistinguishable from not-found to avoid cross-tenant discovery.
        raise NotFoundError("Business not found")
    if _BUSINESS_ROLE_RANK.get(role, 0) < _BUSINESS_ROLE_RANK.get(minimum_role, 1):
        raise PermissionDeniedError("Insufficient business role")
    return business


def require_edit_access(db: Session, user: User, business_id: uuid.UUID) -> Business:
    return require_business_access(db, user, business_id, minimum_role="manager")


class Pagination:
    def __init__(
        self,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ):
        self.limit = limit
        self.offset = offset


PaginationDep = Annotated[Pagination, Depends(Pagination)]
