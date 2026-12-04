"""SaaS billing, public storefront, product orders and payment webhooks."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.core.config import settings
from app.core.deps import CurrentUser, DB, PaginationDep, require_business_access, require_superuser
from app.core.errors import NotFoundError, ValidationError
from app.models.billing import Order, Plan, Subscription
from app.models.business import Business
from app.models.monetization import DigitalProduct
from app.schemas.billing import (
    BillingSummary,
    EntitlementsOut,
    OrderOut,
    PlanOut,
    PlanUpdate,
    ProductCheckout,
    ProductUpdate,
    StoreSettings,
    StoreSettingsOut,
    SubscriptionCheckout,
)
from app.schemas.monetization import ProductOut
from app.services.audit import record_audit
from app.services.billing import BillingService
from app.services.payments import PUBLISHED_PRODUCT_STATUSES, PaymentService

router = APIRouter(tags=["billing"])


def _store_url(business: Business) -> str:
    return f"{settings.app_frontend_url.rstrip('/')}/store/?b={business.slug}"


# --------------------------------------------------------------------------- SaaS billing


@router.get("/billing/plans", response_model=list[PlanOut])
def list_plans(db: DB):
    return BillingService(db).plans()


@router.get("/billing/me", response_model=EntitlementsOut)
def my_entitlements(db: DB, user: CurrentUser):
    service = BillingService(db)
    ent = service.entitlements(user)
    return EntitlementsOut(
        plan_key=ent.plan_key,
        plan_name=ent.plan_name,
        status=ent.status,
        current_period_end=ent.current_period_end,
        limits=ent.limits,
        unlimited=ent.unlimited,
        businesses_used=service.owned_business_count(user),
        payment_provider=settings.effective_payment_provider,
    )


@router.post("/billing/checkout", status_code=201)
def subscription_checkout(payload: SubscriptionCheckout, db: DB, user: CurrentUser):
    if user.is_superuser:
        raise ValidationError("The platform owner account is not billed")
    return PaymentService(db).checkout_subscription(user, payload.plan_key)


@router.get("/billing/orders", response_model=list[OrderOut])
def my_orders(db: DB, user: CurrentUser):
    return db.scalars(
        select(Order)
        .where(Order.user_id == user.id, Order.kind == "subscription")
        .order_by(Order.created_at.desc())
        .limit(50)
    ).all()


@router.get("/billing/admin/orders", response_model=list[OrderOut])
def admin_orders(
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    status: str | None = Query(default=None, max_length=20),
):
    require_superuser(user)
    stmt = select(Order).where(Order.kind == "subscription")
    if status:
        stmt = stmt.where(Order.status == status)
    return db.scalars(
        stmt.order_by(Order.created_at.desc()).offset(pagination.offset).limit(pagination.limit)
    ).all()


@router.post("/billing/admin/orders/{order_id}/confirm", response_model=OrderOut)
def admin_confirm_order(order_id: uuid.UUID, db: DB, user: CurrentUser):
    require_superuser(user)
    order = db.get(Order, order_id)
    if not order or order.kind != "subscription":
        raise NotFoundError("Order not found")
    return PaymentService(db).mark_paid(order, source="manual_confirmation", actor_id=user.id)


@router.patch("/billing/admin/plans/{plan_key}", response_model=PlanOut)
def admin_update_plan(plan_key: str, payload: PlanUpdate, db: DB, user: CurrentUser):
    require_superuser(user)
    plan = db.scalar(select(Plan).where(Plan.key == plan_key))
    if not plan:
        raise NotFoundError("Plan not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(plan, field, value.upper() if field == "currency" else value)
    db.add(plan)
    record_audit(db, action="plan.updated", user_id=user.id, entity_type="plan", entity_id=plan.key)
    db.commit()
    db.refresh(plan)
    return plan


@router.get("/billing/admin/summary", response_model=BillingSummary)
def admin_summary(db: DB, user: CurrentUser):
    require_superuser(user)
    month_start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    paid = select(func.coalesce(func.sum(Order.amount), 0)).where(
        Order.kind == "subscription", Order.status == "paid"
    )
    by_plan = dict(
        db.execute(
            select(Subscription.plan_key, func.count(Subscription.id))
            .where(Subscription.status == "active")
            .group_by(Subscription.plan_key)
        ).all()
    )
    return BillingSummary(
        currency="IDR",
        active_subscriptions=int(
            db.scalar(select(func.count(Subscription.id)).where(Subscription.status == "active")) or 0
        ),
        trialing_subscriptions=int(
            db.scalar(select(func.count(Subscription.id)).where(Subscription.status == "trialing")) or 0
        ),
        paid_this_month=Decimal(str(db.scalar(paid.where(Order.paid_at >= month_start)) or 0)),
        paid_all_time=Decimal(str(db.scalar(paid) or 0)),
        pending_orders=int(
            db.scalar(
                select(func.count(Order.id)).where(Order.kind == "subscription", Order.status == "pending")
            )
            or 0
        ),
        by_plan={str(k): int(v) for k, v in by_plan.items()},
    )


# --------------------------------------------------------------------------- store (owner side)


@router.get("/businesses/{business_id}/store", response_model=StoreSettingsOut)
def get_store_settings(business_id: uuid.UUID, db: DB, user: CurrentUser):
    business = require_business_access(db, user, business_id)
    service = PaymentService(db)
    data = StoreSettings(**{k: v for k, v in service.store_settings(business).items() if k in StoreSettings.model_fields})
    return StoreSettingsOut(
        **data.model_dump(),
        store_url=_store_url(business),
        payment_provider=service._provider_for(business),
    )


@router.put("/businesses/{business_id}/store", response_model=StoreSettingsOut)
def update_store_settings(business_id: uuid.UUID, payload: StoreSettings, db: DB, user: CurrentUser):
    business = require_business_access(db, user, business_id, minimum_role="manager")
    policy = dict(business.policy or {})
    policy["store"] = payload.model_dump()
    business.policy = policy
    db.add(business)
    record_audit(
        db, action="store.updated", user_id=user.id, business_id=business.id,
        entity_type="business", entity_id=str(business.id), details={"enabled": payload.enabled},
    )
    db.commit()
    db.refresh(business)
    return get_store_settings(business_id, db, user)


@router.patch("/monetization/products/{product_id}", response_model=ProductOut)
def update_product(product_id: uuid.UUID, payload: ProductUpdate, db: DB, user: CurrentUser):
    product = db.get(DigitalProduct, product_id)
    if not product:
        raise NotFoundError("Digital product not found")
    require_business_access(db, user, product.business_id, minimum_role="manager")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(product, field, value.upper() if field == "currency" else value)
    if product.status == "active" and (product.price <= 0 or not product.delivery_url.strip()):
        raise ValidationError("An active product needs a price above zero and a delivery URL")
    db.add(product)
    record_audit(
        db, action="product.updated", user_id=user.id, business_id=product.business_id,
        entity_type="digital_product", entity_id=str(product.id), details={"status": product.status},
    )
    db.commit()
    db.refresh(product)
    return product


@router.get("/businesses/{business_id}/orders", response_model=list[OrderOut])
def list_business_orders(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    status: str | None = Query(default=None, max_length=20),
):
    require_business_access(db, user, business_id)
    stmt = select(Order).where(Order.business_id == business_id)
    if status:
        stmt = stmt.where(Order.status == status)
    return db.scalars(
        stmt.order_by(Order.created_at.desc()).offset(pagination.offset).limit(pagination.limit)
    ).all()


@router.post("/businesses/{business_id}/orders/{order_id}/confirm", response_model=OrderOut)
def confirm_business_order(business_id: uuid.UUID, order_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    order = db.get(Order, order_id)
    if not order or order.business_id != business_id:
        raise NotFoundError("Order not found")
    if order.provider != "manual":
        raise ValidationError("Gateway orders are settled automatically by the payment provider")
    return PaymentService(db).mark_paid(order, source="manual_confirmation", actor_id=user.id)


@router.post("/businesses/{business_id}/orders/{order_id}/cancel", response_model=OrderOut)
def cancel_business_order(business_id: uuid.UUID, order_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    order = db.get(Order, order_id)
    if not order or order.business_id != business_id:
        raise NotFoundError("Order not found")
    if order.status == "paid":
        raise ValidationError("Paid orders cannot be canceled; record a refund instead")
    order.status = "canceled"
    db.add(order)
    db.commit()
    db.refresh(order)
    return order


# --------------------------------------------------------------------------- public storefront


@router.get("/public/stores/{slug}")
def public_store(slug: str, db: DB):
    business = db.scalar(select(Business).where(Business.slug == slug, Business.deleted_at.is_(None)))
    store = PaymentService.store_settings(business) if business else {}
    if not business or not store.get("enabled"):
        raise NotFoundError("Store not found")
    products = db.scalars(
        select(DigitalProduct)
        .where(
            DigitalProduct.business_id == business.id,
            DigitalProduct.status.in_(PUBLISHED_PRODUCT_STATUSES),
            DigitalProduct.price > 0,
        )
        .order_by(DigitalProduct.created_at.desc())
    ).all()
    return {
        "name": business.name,
        "slug": business.slug,
        "description": business.description,
        "headline": store.get("headline", ""),
        "products": [
            {
                "id": str(p.id),
                "name": p.name,
                "product_type": p.product_type,
                "description": p.description,
                "price": str(p.price),
                "currency": p.currency,
            }
            for p in products
        ],
    }


@router.post("/public/products/{product_id}/checkout", status_code=201)
def public_checkout(product_id: uuid.UUID, payload: ProductCheckout, db: DB):
    return PaymentService(db).checkout_product(product_id, payload.buyer_name, str(payload.buyer_email))


@router.get("/public/orders/{order_number}")
def public_order(order_number: str, db: DB, t: str = Query(min_length=8, max_length=64)):
    service = PaymentService(db)
    return service.public_view(service.get_public(order_number, t))


# --------------------------------------------------------------------------- webhooks


@router.post("/payments/midtrans/notification", include_in_schema=False)
def midtrans_notification(payload: dict[str, Any], db: DB):
    return PaymentService(db).handle_midtrans_notification(payload)
