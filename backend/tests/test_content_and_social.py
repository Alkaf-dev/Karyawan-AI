from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app.core.database import SessionLocal
from app.models.social import SocialAccount, SocialPlatform


def _ensure_budget(client, headers, business_id):
    response = client.put(
        f"/api/v1/businesses/{business_id}/budgets",
        headers=headers,
        json={
            "month": datetime.now(timezone.utc).strftime("%Y-%m"),
            "total_amount": "10",
            "ai_budget": "5",
            "content_budget": "3",
            "ads_budget": "2",
        },
    )
    assert response.status_code == 200, response.text


def _create_project(client, headers, business_id):
    response = client.post(
        f"/api/v1/businesses/{business_id}/content/projects",
        headers=headers,
        json={
            "title": "QA gate test project",
            "description": "",
            "content_type": "video_long",
            "platforms": ["youtube"],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_content_qa_gate_flags_empty_content(client, business, owner_headers):
    project = _create_project(client, owner_headers, business["id"])
    qa = client.post(
        f"/api/v1/content/projects/{project['id']}/qa",
        headers=owner_headers,
        json={"review_types": ["quality", "compliance"]},
    )
    assert qa.status_code == 200, qa.text
    reviews = qa.json()
    assert len(reviews) == 2
    quality = next(r for r in reviews if r["review_type"] == "quality")
    assert quality["status"] == "failed"
    project_after = client.get(f"/api/v1/content/projects/{project['id']}", headers=owner_headers)
    assert project_after.json()["status"] == "qa_failed"


def test_content_generation_without_provider_returns_503(client, business, owner_headers):
    _ensure_budget(client, owner_headers, business["id"])
    project = _create_project(client, owner_headers, business["id"])
    response = client.post(
        f"/api/v1/content/projects/{project['id']}/ideas/generate",
        headers=owner_headers,
        json={"topic": "AI productivity", "platform": "youtube", "count": 3},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "provider_not_configured"


def test_publishing_disabled_creates_approval(client, business, owner_headers):
    db = SessionLocal()
    try:
        platform = db.query(SocialPlatform).filter(SocialPlatform.key == "youtube").first()
        assert platform is not None
        account = SocialAccount(
            business_id=uuid.UUID(business["id"]),
            platform_id=platform.id,
            platform_key="youtube",
            account_name="Test Channel",
            external_id=f"test-{uuid.uuid4().hex[:6]}",
            status="connected",
        )
        db.add(account)
        db.commit()
        db.refresh(account)
        account_id = str(account.id)
    finally:
        db.close()

    created = client.post(
        f"/api/v1/businesses/{business['id']}/social/posts",
        headers=owner_headers,
        json={
            "title": "Test post",
            "caption": "A truthful test caption.",
            "social_account_ids": [account_id],
        },
    )
    assert created.status_code == 201, created.text
    post_id = created.json()["id"]

    published = client.post(f"/api/v1/social/posts/{post_id}/publish", headers=owner_headers)
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "pending_approval"

    approvals = client.get(
        f"/api/v1/businesses/{business['id']}/approvals", headers=owner_headers
    )
    assert approvals.status_code == 200
    matching = [a for a in approvals.json() if a["action_type"] == "social_publish"]
    assert matching
    assert matching[0]["payload"]["social_post_id"] == post_id


def test_affiliate_link_tracking_redirects(client, business, owner_headers):
    partner = client.post(
        f"/api/v1/businesses/{business['id']}/monetization/partners",
        headers=owner_headers,
        json={"name": "Test Partner", "website": "https://example.com"},
    )
    assert partner.status_code == 201, partner.text
    link = client.post(
        f"/api/v1/businesses/{business['id']}/monetization/links",
        headers=owner_headers,
        json={
            "partner_id": partner.json()["id"],
            "label": "Test link",
            "destination_url": "https://example.com/offer",
        },
    )
    assert link.status_code == 201, link.text
    token = link.json()["tracking_url"].rsplit("/", 1)[-1]
    redirect = client.get(f"/api/v1/r/{token}", follow_redirects=False)
    assert redirect.status_code == 302
    assert redirect.headers["location"] == "https://example.com/offer"

    conversion = client.post(
        f"/api/v1/monetization/links/{link.json()['id']}/conversions",
        headers=owner_headers,
        json={"amount": "49.00", "commission": "4.90", "status": "pending"},
    )
    assert conversion.status_code == 201, conversion.text
    assert conversion.json()["commission"] == "4.90"
