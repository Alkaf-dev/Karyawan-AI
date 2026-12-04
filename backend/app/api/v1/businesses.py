from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Response
from sqlalchemy import select

from app.core.deps import (
    CurrentUser,
    DB,
    PaginationDep,
    member_role,
    require_business_access,
    require_edit_access,
)
from app.core.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from app.models.business import (
    Business,
    BusinessBrand,
    BusinessBudget,
    BusinessGoal,
    BusinessMember,
    BusinessSetting,
)
from app.models.user import User
from app.schemas.business import (
    BrandCreate,
    BrandOut,
    BudgetOut,
    BudgetUpsert,
    BusinessCreate,
    BusinessOut,
    BusinessUpdate,
    GoalCreate,
    GoalOut,
    GoalUpdate,
    MemberCreate,
    MemberOut,
    SettingUpsert,
)
from app.schemas.common import MessageResponse
from app.services.audit import record_audit
from app.services.business_setup import initialize_business
from app.services.billing import BillingService
from app.services.budget import BudgetService
from app.services.office_events import record_office_event

router = APIRouter(tags=["businesses"])


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "business"
    return f"{base}-{uuid.uuid4().hex[:6]}"


def _get_business(db, user, business_id: uuid.UUID, minimum_role: str = "viewer") -> Business:
    return require_business_access(db, user, business_id, minimum_role=minimum_role)


@router.get("/businesses", response_model=list[BusinessOut])
def list_businesses(db: DB, user: CurrentUser, pagination: PaginationDep):
    owned = set(db.scalars(select(Business.id).where(Business.owner_id == user.id)).all())
    member = set(db.scalars(select(BusinessMember.business_id).where(BusinessMember.user_id == user.id)).all())
    ids = owned | member
    if user.is_superuser:
        query = select(Business)
    elif ids:
        query = select(Business).where(Business.id.in_(ids))
    else:
        return []
    return db.scalars(
        query.where(Business.deleted_at.is_(None))
        .order_by(Business.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    ).all()


@router.post("/businesses", response_model=BusinessOut, status_code=201)
def create_business(payload: BusinessCreate, db: DB, user: CurrentUser):
    BillingService(db).assert_can_create_business(user)
    business = Business(
        name=payload.name,
        slug=_slugify(payload.name),
        description=payload.description,
        niche=payload.niche,
        status=payload.status,
        currency=payload.currency,
        timezone=payload.timezone,
        owner_id=user.id,
        policy={
            "autonomy": {
                "enabled": False,
                "publishing_enabled": False,
                "require_approval_platforms": ["tiktok", "x", "pinterest"],
            },
            "max_cost_per_item": "0.10",
        },
    )
    db.add(business)
    db.flush()
    db.add(
        BusinessGoal(
            business_id=business.id,
            title=f"First validated offer for {payload.name}",
            description="Define a goal and complete initial research before scaling.",
            goal_type="validation",
            period="monthly",
            unit="milestone",
        )
    )
    db.commit()
    db.refresh(business)
    initialize_business(db, business.id)
    record_audit(
        db,
        action="business.created",
        user_id=user.id,
        business_id=business.id,
        entity_type="business",
        entity_id=str(business.id),
        commit=True,
    )
    db.refresh(business)
    record_office_event(
        db,
        business.id,
        "business.created",
        payload={
            "name": business.name,
            "niche": business.niche,
            "status": business.status,
        },
    )
    return business


@router.get("/businesses/{business_id}", response_model=BusinessOut)
def get_business(business_id: uuid.UUID, db: DB, user: CurrentUser):
    return _get_business(db, user, business_id)


@router.patch("/businesses/{business_id}", response_model=BusinessOut)
def update_business(business_id: uuid.UUID, payload: BusinessUpdate, db: DB, user: CurrentUser):
    business = _get_business(db, user, business_id, minimum_role="admin")
    for field in ("name", "description", "niche", "status", "currency", "timezone"):
        value = getattr(payload, field)
        if value is not None:
            setattr(business, field, value)
    if payload.policy is not None:
        business.policy = payload.policy
    db.add(business)
    record_audit(
        db,
        action="business.updated",
        user_id=user.id,
        business_id=business.id,
        entity_type="business",
        entity_id=str(business.id),
    )
    db.commit()
    db.refresh(business)
    record_office_event(
        db,
        business.id,
        "business.updated",
        payload={
            "name": business.name,
            "niche": business.niche,
            "status": business.status,
        },
    )
    return business


@router.delete("/businesses/{business_id}", status_code=204)
def archive_business(business_id: uuid.UUID, db: DB, user: CurrentUser):
    business = _get_business(db, user, business_id, minimum_role="owner")
    business.deleted_at = datetime.now(timezone.utc)
    business.status = "archived"
    db.add(business)
    record_audit(
        db,
        action="business.archived",
        user_id=user.id,
        business_id=business.id,
        entity_type="business",
        entity_id=str(business.id),
    )
    db.commit()
    return Response(status_code=204)


@router.get("/businesses/{business_id}/goals", response_model=list[GoalOut])
def list_goals(business_id: uuid.UUID, db: DB, user: CurrentUser):
    _get_business(db, user, business_id)
    return db.scalars(
        select(BusinessGoal)
        .where(BusinessGoal.business_id == business_id)
        .order_by(BusinessGoal.created_at.desc())
    ).all()


@router.post("/businesses/{business_id}/goals", response_model=GoalOut, status_code=201)
def create_goal(business_id: uuid.UUID, payload: GoalCreate, db: DB, user: CurrentUser):
    _get_business(db, user, business_id, minimum_role="manager")
    goal = BusinessGoal(business_id=business_id, **payload.model_dump())
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return goal


@router.patch("/goals/{goal_id}", response_model=GoalOut)
def update_goal(goal_id: uuid.UUID, payload: GoalUpdate, db: DB, user: CurrentUser):
    goal = db.get(BusinessGoal, goal_id)
    if not goal:
        raise NotFoundError("Goal not found")
    _get_business(db, user, goal.business_id, minimum_role="manager")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(goal, field, value)
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return goal


@router.get("/businesses/{business_id}/budgets", response_model=list[BudgetOut])
def list_budgets(business_id: uuid.UUID, db: DB, user: CurrentUser):
    _get_business(db, user, business_id)
    return db.scalars(
        select(BusinessBudget)
        .where(BusinessBudget.business_id == business_id)
        .order_by(BusinessBudget.month.desc())
    ).all()


@router.get("/businesses/{business_id}/budgets/current")
def current_budget(business_id: uuid.UUID, db: DB, user: CurrentUser):
    _get_business(db, user, business_id)
    return BudgetService(db).summary(business_id)


@router.put("/businesses/{business_id}/budgets", response_model=BudgetOut)
def upsert_budget(business_id: uuid.UUID, payload: BudgetUpsert, db: DB, user: CurrentUser):
    business = _get_business(db, user, business_id, minimum_role="manager")
    budget = db.scalar(
        select(BusinessBudget).where(
            BusinessBudget.business_id == business_id, BusinessBudget.month == payload.month
        )
    )
    if not budget:
        budget = BusinessBudget(business_id=business_id, month=payload.month)
        db.add(budget)
    for field in ("total_amount", "ai_budget", "content_budget", "ads_budget", "currency"):
        setattr(budget, field, getattr(payload, field))
    if budget.ai_budget > budget.total_amount:
        raise ValidationError("AI budget cannot exceed the total monthly budget")
    owner = db.get(User, business.owner_id)
    if owner is not None:
        BillingService(db).assert_ai_budget_allowed(owner, budget.ai_budget)
    db.add(budget)
    record_audit(
        db,
        action="budget.upserted",
        user_id=user.id,
        business_id=business_id,
        entity_type="business_budget",
        entity_id=str(budget.id),
        details={"month": payload.month, "ai_budget": str(payload.ai_budget)},
    )
    db.commit()
    db.refresh(budget)
    return budget


@router.get("/businesses/{business_id}/brands", response_model=list[BrandOut])
def list_brands(business_id: uuid.UUID, db: DB, user: CurrentUser):
    _get_business(db, user, business_id)
    return db.scalars(
        select(BusinessBrand).where(BusinessBrand.business_id == business_id)
    ).all()


@router.post("/businesses/{business_id}/brands", response_model=BrandOut, status_code=201)
def create_brand(business_id: uuid.UUID, payload: BrandCreate, db: DB, user: CurrentUser):
    _get_business(db, user, business_id, minimum_role="manager")
    if payload.is_primary:
        for row in db.scalars(
            select(BusinessBrand).where(BusinessBrand.business_id == business_id)
        ).all():
            row.is_primary = False
            db.add(row)
    brand = BusinessBrand(business_id=business_id, **payload.model_dump())
    db.add(brand)
    db.commit()
    db.refresh(brand)
    return brand


@router.get("/businesses/{business_id}/settings")
def list_settings(business_id: uuid.UUID, db: DB, user: CurrentUser):
    _get_business(db, user, business_id)
    rows = db.scalars(select(BusinessSetting).where(BusinessSetting.business_id == business_id)).all()
    return {row.key: row.value for row in rows}


@router.put("/businesses/{business_id}/settings/{key}")
def upsert_setting(business_id: uuid.UUID, key: str, payload: SettingUpsert, db: DB, user: CurrentUser):
    _get_business(db, user, business_id, minimum_role="admin")
    row = db.scalar(
        select(BusinessSetting).where(
            BusinessSetting.business_id == business_id, BusinessSetting.key == key
        )
    )
    if not row:
        row = BusinessSetting(business_id=business_id, key=key, value=payload.value)
        db.add(row)
    else:
        row.value = payload.value
        db.add(row)
    record_audit(
        db,
        action="settings.updated",
        user_id=user.id,
        business_id=business_id,
        entity_type="business_setting",
        entity_id=key,
    )
    db.commit()
    return {"key": key, "value": payload.value}


@router.get("/businesses/{business_id}/members", response_model=list[MemberOut])
def list_members(business_id: uuid.UUID, db: DB, user: CurrentUser):
    _get_business(db, user, business_id, minimum_role="manager")
    return db.scalars(
        select(BusinessMember).where(BusinessMember.business_id == business_id)
    ).all()


@router.post("/businesses/{business_id}/members", response_model=MemberOut, status_code=201)
def add_member(business_id: uuid.UUID, payload: MemberCreate, db: DB, user: CurrentUser):
    business = _get_business(db, user, business_id, minimum_role="admin")
    if payload.member_role not in {"viewer", "manager", "admin"}:
        raise ValidationError("Member role must be viewer, manager or admin")
    target = db.get(User, payload.user_id)
    if not target:
        raise NotFoundError("User not found")
    if target.id == business.owner_id:
        raise ConflictError("The owner is already a member")
    existing = db.scalar(
        select(BusinessMember).where(
            BusinessMember.business_id == business_id, BusinessMember.user_id == target.id
        )
    )
    if existing:
        raise ConflictError("User is already a member of this business")
    member = BusinessMember(
        business_id=business_id,
        user_id=target.id,
        member_role=payload.member_role,
        created_at=datetime.now(timezone.utc),
    )
    db.add(member)
    record_audit(
        db,
        action="business.member_added",
        user_id=user.id,
        business_id=business_id,
        entity_type="business_member",
        entity_id=str(target.id),
        details={"role": payload.member_role},
    )
    db.commit()
    db.refresh(member)
    return member


@router.delete("/businesses/{business_id}/members/{member_id}", response_model=MessageResponse)
def remove_member(business_id: uuid.UUID, member_id: uuid.UUID, db: DB, user: CurrentUser):
    _get_business(db, user, business_id, minimum_role="admin")
    member = db.get(BusinessMember, member_id)
    if not member or member.business_id != business_id:
        raise NotFoundError("Member not found")
    db.delete(member)
    record_audit(
        db,
        action="business.member_removed",
        user_id=user.id,
        business_id=business_id,
        entity_type="business_member",
        entity_id=str(member_id),
    )
    db.commit()
    return MessageResponse(message="Member removed")
