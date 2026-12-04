from __future__ import annotations

import uuid

from fastapi import APIRouter
from sqlalchemy import or_, select

from app.core.deps import CurrentUser, DB, PaginationDep, require_superuser
from app.core.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from app.core.security import hash_password
from app.models.business import Business, BusinessMember
from app.models.user import AuditLog, Role, User
from app.schemas.common import (
    AuditLogOut,
    PermissionOut,
    RoleOut,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.services.audit import record_audit

router = APIRouter(tags=["users"])


@router.get("/users", response_model=list[UserOut])
def list_users(db: DB, user: CurrentUser):
    require_superuser(user)
    return db.scalars(select(User).order_by(User.created_at.asc())).all()


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(payload: UserCreate, db: DB, user: CurrentUser):
    require_superuser(user)
    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise ConflictError("A user with this email already exists")
    roles = []
    if payload.role_names:
        roles = db.scalars(select(Role).where(Role.name.in_(payload.role_names))).all()
        if len(roles) != len(set(payload.role_names)):
            raise ValidationError("One or more role names are invalid")
    created = User(
        email=email,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        is_active=True,
        roles=roles,
    )
    db.add(created)
    record_audit(db, action="users.created", user_id=user.id, entity_type="user", entity_id=str(created.id))
    db.commit()
    db.refresh(created)
    return created


@router.patch("/users/me", response_model=UserOut)
def update_me(payload: UserUpdate, db: DB, user: CurrentUser):
    if payload.is_active is False:
        raise ValidationError("You cannot deactivate your own account")
    if payload.role_names is not None:
        raise PermissionDeniedError("Roles can only be changed by a superuser")
    if payload.full_name is not None:
        user.full_name = payload.full_name
    if payload.password:
        user.password_hash = hash_password(payload.password)
    db.add(user)
    record_audit(db, action="users.self_updated", user_id=user.id)
    db.commit()
    db.refresh(user)
    return user


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: uuid.UUID, payload: UserUpdate, db: DB, user: CurrentUser):
    require_superuser(user)
    target = db.get(User, user_id)
    if not target:
        raise NotFoundError("User not found")
    if payload.full_name is not None:
        target.full_name = payload.full_name
    if payload.is_active is not None:
        if user.id == target.id and not payload.is_active:
            raise ValidationError("You cannot deactivate your own account")
        target.is_active = payload.is_active
    if payload.password:
        target.password_hash = hash_password(payload.password)
    if payload.role_names is not None:
        roles = db.scalars(select(Role).where(Role.name.in_(payload.role_names))).all()
        if len(roles) != len(set(payload.role_names)):
            raise ValidationError("One or more role names are invalid")
        target.roles = list(roles)
    db.add(target)
    record_audit(db, action="users.updated", user_id=user.id, entity_type="user", entity_id=str(target.id))
    db.commit()
    db.refresh(target)
    return target


@router.get("/users/roles", response_model=list[RoleOut])
def list_roles(db: DB, user: CurrentUser):
    return db.scalars(select(Role).order_by(Role.name.asc())).all()


@router.get("/users/permissions", response_model=list[PermissionOut])
def list_permissions(db: DB, user: CurrentUser):
    from app.models.user import Permission

    return db.scalars(select(Permission).order_by(Permission.code.asc())).all()


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    business_id: uuid.UUID | None = None,
    action: str | None = None,
):
    query = select(AuditLog)
    if business_id:
        owned = db.get(Business, business_id)
        allowed = owned and (
            user.is_superuser
            or owned.owner_id == user.id
            or db.scalar(
                select(BusinessMember).where(
                    BusinessMember.business_id == business_id, BusinessMember.user_id == user.id
                )
            )
        )
        if not allowed:
            raise NotFoundError("Business not found")
        query = query.where(AuditLog.business_id == business_id)
    elif not user.is_superuser:
        owned_ids = set(
            db.scalars(select(Business.id).where(Business.owner_id == user.id)).all()
        )
        member_ids = set(
            db.scalars(select(BusinessMember.business_id).where(BusinessMember.user_id == user.id)).all()
        )
        ids = owned_ids | member_ids
        conditions = [AuditLog.user_id == user.id]
        if ids:
            conditions.append(AuditLog.business_id.in_(ids))
        query = query.where(or_(*conditions))
    if action:
        query = query.where(AuditLog.action == action)
    return db.scalars(
        query.order_by(AuditLog.created_at.desc()).offset(pagination.offset).limit(pagination.limit)
    ).all()
