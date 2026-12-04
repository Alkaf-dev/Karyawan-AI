"""Checkout, payment-gateway adapters and order settlement.

Two providers are supported:

* ``manual``: free. The buyer receives transfer/QRIS instructions; an authorised human
  confirms receipt, which settles the order.
* ``midtrans``: Snap redirect checkout. Orders settle only from an HTTP notification whose
  SHA-512 signature verifies against ``MIDTRANS_SERVER_KEY`` and whose amount matches.

Midtrans collects money into the platform operator's merchant account, so it is used for
SaaS subscriptions and for products of businesses owned by a superuser (the operator).
Products of other tenants always use manual instructions that pay the tenant directly.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import (
    AuthenticationError,
    ExternalServiceError,
    NotFoundError,
    ValidationError,
)
from app.models.billing import Order
from app.models.business import Business
from app.models.monetization import DigitalProduct, ProductSale, RevenueRecord
from app.models.user import User
from app.services.audit import notify, record_audit
from app.services.billing import BillingService
from app.services.finance import FinanceService

logger = logging.getLogger("karyawan.payments")

PUBLISHED_PRODUCT_STATUSES = {"active", "published", "live"}

MIDTRANS_STATUS_MAP = {
    "settlement": "paid",
    "capture": "paid",  # only when fraud_status == accept, see below
    "pending": "pending",
    "deny": "failed",
    "cancel": "canceled",
    "failure": "failed",
    "expire": "expired",
    "refund": "refunded",
    "partial_refund": "refunded",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def new_order_number() -> str:
    return f"KAI-{_now():%Y%m%d}-{secrets.token_hex(4).upper()}"


class MidtransGateway:
    def __init__(self) -> None:
        self.server_key = settings.midtrans_server_key.strip()
        if settings.midtrans_is_production:
            self.snap_url = "https://app.midtrans.com/snap/v1/transactions"
        else:
            self.snap_url = "https://app.sandbox.midtrans.com/snap/v1/transactions"

    def _auth_header(self) -> str:
        return "Basic " + base64.b64encode(f"{self.server_key}:".encode()).decode()

    def create_transaction(self, order: Order, item_name: str, finish_url: str) -> dict:
        if order.currency.upper() != "IDR":
            raise ValidationError("Midtrans only accepts IDR. Set the price currency to IDR.")
        gross = int(Decimal(order.amount).quantize(Decimal("1")))
        body = {
            "transaction_details": {"order_id": order.order_number, "gross_amount": gross},
            "item_details": [
                {"id": str(order.product_id or order.plan_key or "item")[:50], "price": gross,
                 "quantity": 1, "name": item_name[:50]}
            ],
            "customer_details": {"first_name": order.buyer_name[:50], "email": order.buyer_email},
            "callbacks": {"finish": finish_url},
            "expiry": {"unit": "hours", "duration": settings.payment_order_ttl_hours},
        }
        try:
            response = httpx.post(
                self.snap_url,
                json=body,
                headers={"Authorization": self._auth_header(), "Accept": "application/json"},
                timeout=20,
            )
        except httpx.HTTPError as exc:
            raise ExternalServiceError(f"Midtrans is unreachable: {exc}") from exc
        if response.status_code >= 300:
            raise ExternalServiceError(
                "Midtrans rejected the transaction",
                details={"status": response.status_code, "body": response.text[:500]},
            )
        data = response.json()
        return {"payment_url": data.get("redirect_url", ""), "provider_ref": data.get("token", "")}

    def verify_signature(self, payload: dict) -> bool:
        raw = (
            f"{payload.get('order_id', '')}{payload.get('status_code', '')}"
            f"{payload.get('gross_amount', '')}{self.server_key}"
        )
        expected = hashlib.sha512(raw.encode()).hexdigest()
        return hmac.compare_digest(expected, str(payload.get("signature_key", "")))


class PaymentService:
    def __init__(self, db: Session):
        self.db = db

    # ----- helpers -----
    def _provider_for(self, business: Business | None) -> str:
        provider = settings.effective_payment_provider
        if provider == "midtrans" and business is not None:
            owner = self.db.get(User, business.owner_id)
            if not owner or not owner.is_superuser:
                return "manual"
        return provider

    @staticmethod
    def store_settings(business: Business) -> dict:
        return dict((business.policy or {}).get("store") or {})

    def _manual_instructions(self, business: Business | None) -> str:
        if business is not None:
            text = str(self.store_settings(business).get("payment_instructions") or "").strip()
            if text:
                return text
        return settings.manual_payment_instructions.strip()

    def order_url(self, order: Order) -> str:
        base = settings.app_frontend_url.rstrip("/")
        return f"{base}/order/?n={order.order_number}&t={order.access_token}"

    def _start_payment(self, order: Order, business: Business | None, item_name: str) -> dict:
        provider = self._provider_for(business)
        order.provider = provider
        instructions = ""
        if provider == "midtrans":
            result = MidtransGateway().create_transaction(order, item_name, self.order_url(order))
            order.payment_url = result["payment_url"]
            order.provider_ref = result["provider_ref"]
        else:
            instructions = self._manual_instructions(business)
            if not instructions:
                raise ValidationError(
                    "Payments are not set up yet: add payment instructions (bank account / QRIS) "
                    "in the store settings, or configure Midtrans."
                )
            order.meta = {**(order.meta or {}), "instructions": instructions}
        self.db.add(order)
        self.db.commit()
        self.db.refresh(order)
        return self.public_view(order)

    # ----- checkout -----
    def checkout_product(self, product_id: uuid.UUID, buyer_name: str, buyer_email: str) -> dict:
        product = self.db.get(DigitalProduct, product_id)
        if not product or product.status not in PUBLISHED_PRODUCT_STATUSES:
            raise NotFoundError("Product not available")
        business = self.db.get(Business, product.business_id)
        if not business or business.deleted_at is not None or not self.store_settings(business).get("enabled"):
            raise NotFoundError("Product not available")
        if product.price <= 0:
            raise ValidationError("This product has no price set")
        order = Order(
            order_number=new_order_number(),
            kind="product",
            business_id=business.id,
            product_id=product.id,
            buyer_name=buyer_name.strip(),
            buyer_email=buyer_email.strip().lower(),
            amount=product.price,
            currency=product.currency.upper(),
            status="pending",
            access_token=secrets.token_urlsafe(24),
            expires_at=_now() + timedelta(hours=settings.payment_order_ttl_hours),
            meta={"product_name": product.name},
        )
        return self._start_payment(order, business, product.name)

    def checkout_subscription(self, user: User, plan_key: str) -> dict:
        billing = BillingService(self.db)
        plan = billing.plan(plan_key)
        if not plan or not plan.is_active:
            raise NotFoundError("Plan not found")
        if plan.price <= 0:
            raise ValidationError("The free plan does not need a payment")
        order = Order(
            order_number=new_order_number(),
            kind="subscription",
            user_id=user.id,
            plan_key=plan.key,
            buyer_name=user.full_name or user.email,
            buyer_email=user.email,
            amount=plan.price,
            currency=plan.currency.upper(),
            status="pending",
            access_token=secrets.token_urlsafe(24),
            expires_at=_now() + timedelta(hours=settings.payment_order_ttl_hours),
            meta={"plan_name": plan.name, "interval_days": plan.interval_days},
        )
        return self._start_payment(order, None, f"{settings.app_name} {plan.name}")

    # ----- views -----
    def public_view(self, order: Order) -> dict:
        view = {
            "order_number": order.order_number,
            "access_token": order.access_token,
            "kind": order.kind,
            "status": order.status,
            "amount": str(order.amount),
            "currency": order.currency,
            "provider": order.provider,
            "payment_url": order.payment_url,
            "instructions": (order.meta or {}).get("instructions", ""),
            "item_name": (order.meta or {}).get("product_name") or (order.meta or {}).get("plan_name", ""),
            "expires_at": order.expires_at.isoformat() if order.expires_at else None,
            "paid_at": order.paid_at.isoformat() if order.paid_at else None,
            "order_url": self.order_url(order),
            "delivery_url": None,
        }
        if order.status == "paid" and order.kind == "product" and order.product_id:
            product = self.db.get(DigitalProduct, order.product_id)
            view["delivery_url"] = product.delivery_url if product else None
        return view

    def get_public(self, order_number: str, access_token: str) -> Order:
        order = self.db.scalar(select(Order).where(Order.order_number == order_number))
        if not order or not hmac.compare_digest(order.access_token, access_token or ""):
            raise NotFoundError("Order not found")
        return order

    # ----- settlement -----
    def mark_paid(self, order: Order, *, source: str, actor_id: uuid.UUID | None = None) -> Order:
        """Idempotently settle an order and book its revenue."""
        if order.status == "paid":
            return order
        if order.status in {"refunded", "canceled"}:
            raise ValidationError(f"Order in status '{order.status}' cannot be marked paid")
        order.status = "paid"
        order.paid_at = _now()
        order.meta = {**(order.meta or {}), "settled_by": source}
        self.db.add(order)

        if order.kind == "product" and order.business_id and order.product_id:
            sale = ProductSale(
                digital_product_id=order.product_id,
                business_id=order.business_id,
                buyer_email=order.buyer_email,
                amount=order.amount,
                currency=order.currency,
                status="completed",
                external_order_id=order.order_number,
                sold_at=order.paid_at,
            )
            self.db.add(sale)
            notify(
                self.db,
                business_id=order.business_id,
                severity="success",
                title=f"New sale: {(order.meta or {}).get('product_name', 'product')}",
                message=f"{order.currency} {order.amount} from {order.buyer_email} ({order.order_number}).",
                meta={"order_number": order.order_number},
            )
            record_audit(
                self.db, action="order.paid", user_id=actor_id, business_id=order.business_id,
                entity_type="order", entity_id=str(order.id), details={"source": source},
            )
            FinanceService(self.db).record_revenue(
                RevenueRecord(
                    business_id=order.business_id,
                    source_type="digital_product",
                    source_id=order.id,
                    description=f"Order {order.order_number}: {(order.meta or {}).get('product_name', '')}"[:500],
                    amount=order.amount,
                    currency=order.currency,
                    status="actual",
                    recognized_at=order.paid_at,
                    period=order.paid_at.strftime("%Y-%m"),
                    meta={"order_number": order.order_number, "provider": order.provider},
                )
            )
        elif order.kind == "subscription" and order.user_id:
            days = int((order.meta or {}).get("interval_days") or 30)
            BillingService(self.db).activate(order.user_id, order.plan_key, days=days)
            notify(
                self.db,
                user_id=order.user_id,
                severity="success",
                title="Payment received, plan active",
                message=f"Your {(order.meta or {}).get('plan_name', order.plan_key)} plan is active for {days} days.",
                meta={"order_number": order.order_number},
            )
            record_audit(
                self.db, action="subscription.paid", user_id=actor_id or order.user_id,
                entity_type="order", entity_id=str(order.id), details={"plan": order.plan_key, "source": source},
            )
            self.db.commit()
        else:
            self.db.commit()
        self.db.refresh(order)
        return order

    def handle_midtrans_notification(self, payload: dict) -> dict:
        if not settings.midtrans_configured:
            raise ValidationError("Midtrans is not configured")
        gateway = MidtransGateway()
        if not gateway.verify_signature(payload):
            raise AuthenticationError("Invalid Midtrans signature")
        order = self.db.scalar(select(Order).where(Order.order_number == str(payload.get("order_id", ""))))
        if not order:
            # Acknowledge so Midtrans stops retrying notifications for unknown/test orders.
            return {"status": "ignored", "reason": "unknown_order"}

        try:
            gross = Decimal(str(payload.get("gross_amount", "0")))
        except Exception:
            gross = Decimal("-1")
        if gross.quantize(Decimal("1")) != Decimal(order.amount).quantize(Decimal("1")):
            logger.error("Midtrans amount mismatch for %s: %s", order.order_number, gross)
            return {"status": "ignored", "reason": "amount_mismatch"}

        tx_status = str(payload.get("transaction_status", ""))
        new_status = MIDTRANS_STATUS_MAP.get(tx_status)
        if tx_status == "capture" and str(payload.get("fraud_status", "accept")) != "accept":
            new_status = "pending"
        order.meta = {
            **(order.meta or {}),
            "midtrans": {
                "transaction_id": payload.get("transaction_id"),
                "transaction_status": tx_status,
                "payment_type": payload.get("payment_type"),
            },
        }
        if new_status == "paid":
            self.mark_paid(order, source="midtrans")
        elif new_status and order.status != "paid":
            order.status = new_status
            self.db.add(order)
            self.db.commit()
        elif new_status == "refunded":
            order.status = "refunded"
            self.db.add(order)
            self.db.commit()
        return {"status": "ok", "order_status": order.status}

    def expire_stale(self) -> int:
        now = _now()
        stale = self.db.scalars(
            select(Order).where(Order.status == "pending", Order.expires_at.is_not(None))
        ).all()
        count = 0
        for order in stale:
            if _aware(order.expires_at) <= now:
                order.status = "expired"
                self.db.add(order)
                count += 1
        self.db.commit()
        return count
