from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.billing import Order
from app.services.payments import PaymentService


@pytest.fixture
def manual_payments(monkeypatch):
    monkeypatch.setattr(settings, "payment_provider", "manual")
    monkeypatch.setattr(settings, "manual_payment_instructions", "Transfer to BCA 123 a.n. Test")


def _register(client, **overrides):
    email = f"signup-{uuid.uuid4().hex[:8]}@example.com"
    body = {"email": email, "password": "SignupPass123!", "full_name": "Signup User", **overrides}
    response = client.post("/api/v1/auth/register", json=body)
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}, email


def _publish_product(client, headers, business_id, price="50000"):
    product = client.post(
        f"/api/v1/businesses/{business_id}/monetization/products",
        headers=headers,
        json={"name": "Prompt Pack", "price": price, "currency": "IDR", "delivery_url": "https://example.com/dl"},
    )
    assert product.status_code == 201, product.text
    product_id = product.json()["id"]
    updated = client.patch(
        f"/api/v1/monetization/products/{product_id}", headers=headers, json={"status": "active"}
    )
    assert updated.status_code == 200, updated.text
    return product_id


def test_register_starts_trial_and_is_not_superuser(client):
    headers, email = _register(client)
    me = client.get("/api/v1/auth/me", headers=headers).json()
    assert me["email"] == email and me["is_superuser"] is False
    ent = client.get("/api/v1/billing/me", headers=headers).json()
    assert ent["status"] == "trialing"
    assert ent["plan_key"] == settings.trial_plan_key
    # A self-registered user must not reach superuser-only endpoints.
    assert client.get("/api/v1/users", headers=headers).status_code == 403


def test_duplicate_registration_conflicts(client):
    _, email = _register(client)
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "SignupPass123!", "full_name": "Again"},
    )
    assert response.status_code == 409


def test_plan_limits_enforced_after_trial_expires(client):
    headers, email = _register(client)
    db = SessionLocal()
    try:
        from sqlalchemy import select

        from app.models.billing import Subscription
        from app.models.user import User

        user = db.scalar(select(User).where(User.email == email))
        sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id))
        sub.current_period_end = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    finally:
        db.close()

    ent = client.get("/api/v1/billing/me", headers=headers).json()
    assert ent["plan_key"] == "free"

    first = client.post("/api/v1/businesses", headers=headers, json={"name": f"Free Biz {uuid.uuid4().hex[:6]}"})
    assert first.status_code == 201, first.text
    second = client.post("/api/v1/businesses", headers=headers, json={"name": f"Free Biz {uuid.uuid4().hex[:6]}"})
    assert second.status_code == 403
    assert second.json()["error"]["details"]["limit"] == "max_businesses"

    business_id = first.json()["id"]
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    over = client.put(
        f"/api/v1/businesses/{business_id}/budgets",
        headers=headers,
        json={"month": month, "total_amount": "100", "ai_budget": "50"},
    )
    assert over.status_code == 403
    autopilot = client.post(
        f"/api/v1/businesses/{business_id}/autopilot/runs",
        headers=headers,
        json={"topic": "budget meals", "platforms": ["youtube"]},
    )
    assert autopilot.status_code == 403


def test_product_store_checkout_manual_confirm_books_revenue(client, owner_headers, business, manual_payments):
    business_id = business["id"]
    product_id = _publish_product(client, owner_headers, business_id)

    # Store is disabled until the owner turns it on.
    assert client.get(f"/api/v1/public/stores/{business['slug']}").status_code == 404
    store = client.put(
        f"/api/v1/businesses/{business_id}/store",
        headers=owner_headers,
        json={"enabled": True, "headline": "Tools", "payment_instructions": "QRIS: scan code"},
    )
    assert store.status_code == 200, store.text
    public = client.get(f"/api/v1/public/stores/{business['slug']}").json()
    assert [p["id"] for p in public["products"]] == [product_id]

    checkout = client.post(
        f"/api/v1/public/products/{product_id}/checkout",
        json={"buyer_name": "Budi", "buyer_email": "budi@example.com"},
    )
    assert checkout.status_code == 201, checkout.text
    order = checkout.json()
    assert order["status"] == "pending"
    assert order["provider"] == "manual"
    assert order["instructions"] == "QRIS: scan code"
    assert order["delivery_url"] is None

    # Wrong token never reveals the order.
    assert client.get(f"/api/v1/public/orders/{order['order_number']}?t=wrong-token-123").status_code == 404

    orders = client.get(f"/api/v1/businesses/{business_id}/orders", headers=owner_headers).json()
    order_id = orders[0]["id"]
    confirmed = client.post(
        f"/api/v1/businesses/{business_id}/orders/{order_id}/confirm", headers=owner_headers
    )
    assert confirmed.status_code == 200 and confirmed.json()["status"] == "paid"
    # Idempotent: confirming twice does not double-book revenue.
    client.post(f"/api/v1/businesses/{business_id}/orders/{order_id}/confirm", headers=owner_headers)

    status = client.get(
        f"/api/v1/public/orders/{order['order_number']}?t={order['access_token']}"
    ).json()
    assert status["status"] == "paid"
    assert status["delivery_url"] == "https://example.com/dl"

    revenue = client.get(f"/api/v1/businesses/{business_id}/finance/revenue", headers=owner_headers).json()
    booked = [r for r in revenue if r["source_type"] == "digital_product"]
    assert len(booked) == 1
    assert booked[0]["status"] == "actual" and float(booked[0]["amount"]) == 50000
    sales = client.get(f"/api/v1/businesses/{business_id}/monetization/sales", headers=owner_headers).json()
    assert len(sales) == 1 and sales[0]["status"] == "completed"


def test_checkout_requires_payment_setup(client, owner_headers, business, monkeypatch):
    monkeypatch.setattr(settings, "payment_provider", "manual")
    monkeypatch.setattr(settings, "manual_payment_instructions", "")
    product_id = _publish_product(client, owner_headers, business["id"])
    client.put(f"/api/v1/businesses/{business['id']}/store", headers=owner_headers, json={"enabled": True})
    response = client.post(
        f"/api/v1/public/products/{product_id}/checkout",
        json={"buyer_name": "Budi", "buyer_email": "budi@example.com"},
    )
    assert response.status_code == 422


def test_active_product_requires_price_and_delivery(client, owner_headers, business):
    product = client.post(
        f"/api/v1/businesses/{business['id']}/monetization/products",
        headers=owner_headers,
        json={"name": "No delivery", "price": "10", "currency": "IDR"},
    ).json()
    response = client.patch(
        f"/api/v1/monetization/products/{product['id']}", headers=owner_headers, json={"status": "active"}
    )
    assert response.status_code == 422


def test_subscription_checkout_and_admin_confirm(client, owner_headers, manual_payments):
    headers, _ = _register(client)
    checkout = client.post("/api/v1/billing/checkout", headers=headers, json={"plan_key": "pro"})
    assert checkout.status_code == 201, checkout.text
    assert checkout.json()["instructions"].startswith("Transfer")

    pending = client.get("/api/v1/billing/admin/orders?status=pending", headers=owner_headers).json()
    order = next(o for o in pending if o["order_number"] == checkout.json()["order_number"])
    assert client.post(f"/api/v1/billing/admin/orders/{order['id']}/confirm", headers=headers).status_code == 403
    confirmed = client.post(f"/api/v1/billing/admin/orders/{order['id']}/confirm", headers=owner_headers)
    assert confirmed.status_code == 200 and confirmed.json()["status"] == "paid"

    ent = client.get("/api/v1/billing/me", headers=headers).json()
    assert ent["plan_key"] == "pro" and ent["status"] == "active"
    summary = client.get("/api/v1/billing/admin/summary", headers=owner_headers).json()
    assert summary["active_subscriptions"] >= 1


def test_midtrans_notification_signature_and_settlement(client, monkeypatch):
    server_key = "SB-Mid-server-test"
    monkeypatch.setattr(settings, "midtrans_server_key", server_key)
    monkeypatch.setattr(settings, "payment_provider", "midtrans")

    headers, email = _register(client)
    db = SessionLocal()
    try:
        from sqlalchemy import select

        from app.models.user import User

        user = db.scalar(select(User).where(User.email == email))
        order = Order(
            order_number=f"KAI-TEST-{uuid.uuid4().hex[:8].upper()}",
            kind="subscription",
            user_id=user.id,
            plan_key="starter",
            buyer_email=email,
            amount=99000,
            currency="IDR",
            status="pending",
            provider="midtrans",
            access_token=uuid.uuid4().hex,
            meta={"interval_days": 30, "plan_name": "Starter"},
        )
        db.add(order)
        db.commit()
        order_number = order.order_number
    finally:
        db.close()

    payload = {
        "order_id": order_number,
        "status_code": "200",
        "gross_amount": "99000.00",
        "transaction_status": "settlement",
        "fraud_status": "accept",
        "signature_key": "bad",
    }
    assert client.post("/api/v1/payments/midtrans/notification", json=payload).status_code == 401

    payload["signature_key"] = hashlib.sha512(
        f"{order_number}20099000.00{server_key}".encode()
    ).hexdigest()
    tampered = {**payload, "gross_amount": "1.00"}
    tampered["signature_key"] = hashlib.sha512(f"{order_number}2001.00{server_key}".encode()).hexdigest()
    assert client.post("/api/v1/payments/midtrans/notification", json=tampered).json()["status"] == "ignored"

    ok = client.post("/api/v1/payments/midtrans/notification", json=payload)
    assert ok.status_code == 200 and ok.json()["order_status"] == "paid"
    ent = client.get("/api/v1/billing/me", headers=headers).json()
    assert ent["plan_key"] == "starter" and ent["status"] == "active"


def test_expire_stale_orders():
    db = SessionLocal()
    try:
        order = Order(
            order_number=f"KAI-OLD-{uuid.uuid4().hex[:8].upper()}",
            kind="subscription",
            plan_key="starter",
            amount=1,
            currency="IDR",
            status="pending",
            access_token=uuid.uuid4().hex,
            expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
        )
        db.add(order)
        db.commit()
        assert PaymentService(db).expire_stale() >= 1
        db.refresh(order)
        assert order.status == "expired"
    finally:
        db.close()
