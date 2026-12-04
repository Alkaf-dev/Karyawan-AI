from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from app.core.database import SessionLocal
from app.models.content import ContentAsset, ContentIdea, ContentReview, ContentScript
from app.models.social import SocialAccount, SocialPlatform, SocialPost, SocialPostPlatform
from app.services.content_factory import ContentFactory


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


def test_autopilot_is_listed_as_template(client, owner_headers):
    response = client.get("/api/v1/workflows/templates", headers=owner_headers)
    assert response.status_code == 200, response.text
    keys = {template["key"] for template in response.json()}
    assert "content_autopilot" in keys


def test_autopilot_without_provider_fails_cleanly(client, business, owner_headers):
    _ensure_budget(client, owner_headers, business["id"])
    response = client.post(
        f"/api/v1/businesses/{business['id']}/autopilot/runs",
        headers=owner_headers,
        json={
            "topic": "Practical AI workflows for small teams",
            "platforms": ["youtube"],
            "generate_thumbnail": False,
            "generate_voiceover": False,
            "render_video": False,
        },
    )
    assert response.status_code == 202, response.text
    run = response.json()
    assert run["status"] == "failed"
    assert "provider" in run["error"].lower()
    assert run["state"]["progress"] == "failed"

    listed = client.get(
        f"/api/v1/businesses/{business['id']}/autopilot/runs", headers=owner_headers
    )
    assert listed.status_code == 200, listed.text
    assert any(item["id"] == run["id"] for item in listed.json())

    fetched = client.get(f"/api/v1/autopilot/runs/{run['id']}", headers=owner_headers)
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["id"] == run["id"]


def _connect_youtube(business_id: str) -> str:
    db = SessionLocal()
    try:
        platform = db.query(SocialPlatform).filter(SocialPlatform.key == "youtube").first()
        assert platform is not None
        account = SocialAccount(
            business_id=uuid.UUID(business_id),
            platform_id=platform.id,
            platform_key="youtube",
            account_name="Autopilot Channel",
            external_id=f"autopilot-{uuid.uuid4().hex[:6]}",
            status="connected",
        )
        db.add(account)
        db.commit()
        db.refresh(account)
        return str(account.id)
    finally:
        db.close()


def _patch_content_factory(monkeypatch):
    def fake_ideas(self, business, *, project_id, topic, platform, count, objective=""):
        idea = ContentIdea(
            business_id=business.id,
            project_id=project_id,
            title=topic,
            hook="A practical hook",
            angle="A truthful angle for the audience.",
            target_audience="Small teams",
            outline=["First point", "Second point"],
            strategic_objective=objective,
            status="proposed",
        )
        self.db.add(idea)
        self.db.commit()
        self.db.refresh(idea)
        return [idea]

    def fake_script(self, business, project, *, language="en", duration_minutes=8, tone=""):
        script = ContentScript(
            project_id=project.id,
            business_id=business.id,
            version=1,
            language=language,
            title=project.title,
            hook="A practical hook",
            body="This is a complete and truthful script body. " * 20,
            cta="Subscribe for more.",
            word_count=160,
        )
        project.status = "script_ready"
        self.db.add_all([script, project])
        self.db.commit()
        self.db.refresh(script)
        return script

    def fake_seo(self, business, project, keyword_notes=""):
        asset = ContentAsset(
            project_id=project.id,
            business_id=business.id,
            asset_type="seo_metadata",
            name="SEO metadata",
            mime_type="application/json",
            meta={"tags": ["ai", "workflow"]},
        )
        self.db.add(asset)
        self.db.commit()
        return asset.meta

    def fake_thumbnail(self, business, project, prompt=None):
        asset = ContentAsset(
            project_id=project.id,
            business_id=business.id,
            asset_type="thumbnail",
            name="Thumbnail",
            storage_url="/media/images/thumbnail.png",
            mime_type="image/png",
        )
        self.db.add(asset)
        self.db.commit()
        self.db.refresh(asset)
        return asset

    def fake_voiceover(self, business, project, text=None):
        asset = ContentAsset(
            project_id=project.id,
            business_id=business.id,
            asset_type="audio",
            name="Narration",
            storage_url="/media/audio/narration.mp3",
            mime_type="audio/mpeg",
        )
        self.db.add(asset)
        self.db.commit()
        self.db.refresh(asset)
        return asset

    def fake_render(self, business, project, aspect_ratio="16:9"):
        asset = ContentAsset(
            project_id=project.id,
            business_id=business.id,
            asset_type="video",
            name="Render",
            storage_url="/media/videos/render.mp4",
            mime_type="video/mp4",
            meta={"aspect_ratio": aspect_ratio},
        )
        self.db.add(asset)
        self.db.commit()
        self.db.refresh(asset)
        return asset

    def fake_qa(self, business, project, review_types=None):
        reviews = []
        for review_type in review_types or ["quality", "platform_policy", "compliance"]:
            review = ContentReview(
                project_id=project.id,
                business_id=business.id,
                review_type=review_type,
                status="passed",
                score=Decimal("90"),
                findings=[],
                notes="Mocked QA pass.",
            )
            self.db.add(review)
            reviews.append(review)
        project.status = "qa_passed"
        self.db.add(project)
        self.db.commit()
        for review in reviews:
            self.db.refresh(review)
        return reviews

    def fake_repurpose(self, business, project, platforms):
        created = []
        for platform in platforms:
            post = SocialPost(
                business_id=business.id,
                content_project_id=project.id,
                title=project.title,
                caption=f"{platform} caption for the autopilot test.",
                hashtags=["ai", "workflow"],
                status="draft",
            )
            self.db.add(post)
            self.db.commit()
            self.db.refresh(post)
            created.append((platform, post))
        return created

    monkeypatch.setattr(ContentFactory, "generate_ideas", fake_ideas)
    monkeypatch.setattr(ContentFactory, "generate_script", fake_script)
    monkeypatch.setattr(ContentFactory, "generate_seo", fake_seo)
    monkeypatch.setattr(ContentFactory, "generate_thumbnail", fake_thumbnail)
    monkeypatch.setattr(ContentFactory, "generate_voiceover", fake_voiceover)
    monkeypatch.setattr(ContentFactory, "render_video", fake_render)
    monkeypatch.setattr(ContentFactory, "run_qa", fake_qa)
    monkeypatch.setattr(ContentFactory, "repurpose_by_platform", fake_repurpose)


def test_autopilot_creates_platform_drafts_and_approval(
    client, business, owner_headers, monkeypatch
):
    _ensure_budget(client, owner_headers, business["id"])
    _connect_youtube(business["id"])
    _patch_content_factory(monkeypatch)

    response = client.post(
        f"/api/v1/businesses/{business['id']}/autopilot/runs",
        headers=owner_headers,
        json={
            "topic": "Autopilot approval test",
            "platforms": ["youtube"],
            "content_type": "video_short",
            "duration_minutes": 1,
            "auto_publish": False,
        },
    )
    assert response.status_code == 202, response.text
    run = response.json()
    assert run["status"] == "awaiting_approval", run
    assert run["state"]["qa_status"] == "passed"
    assert run["state"]["project_id"]
    assert len(run["state"]["social_post_ids"]) == 1
    assert run["state"]["approval_id"]

    approvals = client.get(
        f"/api/v1/businesses/{business['id']}/approvals", headers=owner_headers
    )
    assert approvals.status_code == 200, approvals.text
    approval = next(
        item for item in approvals.json() if item["action_type"] == "content_autopilot_publish"
    )
    assert approval["payload"]["social_post_ids"] == run["state"]["social_post_ids"]
    assert approval["payload"]["workflow_run_id"] == run["id"]

    db = SessionLocal()
    try:
        post = db.get(SocialPost, uuid.UUID(run["state"]["social_post_ids"][0]))
        assert post is not None
        assert post.status == "pending_approval"
        target = db.query(SocialPostPlatform).filter(
            SocialPostPlatform.social_post_id == post.id
        ).first()
        assert target is not None
        assert target.status == "pending_approval"
        assert target.platform_key == "youtube"
    finally:
        db.close()

    from app.services.social import SocialService

    def fake_publish(self, post, *, approved=False):
        post.status = "published"
        self.db.add(post)
        for target in self.db.query(SocialPostPlatform).filter(
            SocialPostPlatform.social_post_id == post.id
        ).all():
            target.status = "published"
            self.db.add(target)
        self.db.commit()
        return {
            "post_id": post.id,
            "status": "published",
            "results": [{"platform": "youtube", "status": "published", "external_id": "mock"}],
        }

    monkeypatch.setattr(SocialService, "publish_post", fake_publish)
    decision = client.post(
        f"/api/v1/approvals/{approval['id']}/decide",
        headers=owner_headers,
        json={"decision": "approved", "note": "Approved in test"},
    )
    assert decision.status_code == 200, decision.text
    completed = client.get(f"/api/v1/autopilot/runs/{run['id']}", headers=owner_headers)
    assert completed.status_code == 200, completed.text
    completed_run = completed.json()
    assert completed_run["status"] == "completed"
    assert completed_run["state"]["publish_results"][0]["status"] == "published"


def test_autopilot_auto_publish_marks_run_completed(
    client, business, owner_headers, monkeypatch
):
    _ensure_budget(client, owner_headers, business["id"])
    _connect_youtube(business["id"])
    _patch_content_factory(monkeypatch)

    from app.services.social import SocialService

    def fake_publish(self, post, *, approved=False):
        post.status = "published"
        self.db.add(post)
        for target in self.db.query(SocialPostPlatform).filter(
            SocialPostPlatform.social_post_id == post.id
        ).all():
            target.status = "published"
            self.db.add(target)
        self.db.commit()
        return {
            "post_id": post.id,
            "status": "published",
            "results": [{"platform": "youtube", "status": "published", "external_id": "mock"}],
        }

    monkeypatch.setattr(SocialService, "publish_post", fake_publish)

    response = client.post(
        f"/api/v1/businesses/{business['id']}/autopilot/runs",
        headers=owner_headers,
        json={
            "topic": "Autopilot publish test",
            "platforms": ["youtube"],
            "duration_minutes": 1,
            "auto_publish": True,
        },
    )
    assert response.status_code == 202, response.text
    run = response.json()
    assert run["status"] == "completed", run
    assert run["state"]["publish_results"][0]["status"] == "published"
    assert run["state"]["approval_id"] is None

    db = SessionLocal()
    try:
        post = db.get(SocialPost, uuid.UUID(run["state"]["social_post_ids"][0]))
        assert post is not None
        assert post.status == "published"
    finally:
        db.close()
