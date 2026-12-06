from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.content import ContentAsset, ContentProject, ContentScript
from app.models.local_render import LocalRenderJob, RenderAgent
from app.services import content_factory as factory_module
from app.services import local_render as local_module
from app.services.content_factory import ContentFactory
from app.services.media import MediaService
from app.services.storage import get_storage

BODY = (
    "## 1. Hutan Tarik\n\nRaden Wijaya membuka hutan Tarik.\n\n[VISUAL] Hutan lebat.\n\n"
    "## 2. Pemberontakan\n\nRanggalawe memberontak.\n\n[VISUAL] Prajurit berkuda.\n"
)
TOKEN = "agent-test-token-0123456789"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
MP4 = b"\x00\x00\x00\x18ftypisom" + b"0" * 32


def _project(business_id: uuid.UUID) -> uuid.UUID:
    from decimal import Decimal

    from app.models.business import BusinessBudget
    from app.services.budget import BudgetService

    db = SessionLocal()
    month = BudgetService.current_month()
    if not db.scalar(select(BusinessBudget).where(BusinessBudget.business_id == business_id)):
        db.add(BusinessBudget(business_id=business_id, month=month, total_amount=Decimal("5"), ai_budget=Decimal("4")))
        db.commit()
    try:
        project = ContentProject(business_id=business_id, title="Gajah Mada", status="script_ready")
        db.add(project)
        db.flush()
        db.add(ContentScript(project_id=project.id, business_id=business_id, hook="Hook.", body=BODY, cta="CTA."))
        url, _ = get_storage().save_bytes(b"mp3", "narration.mp3", subdir="audio")
        db.add(ContentAsset(project_id=project.id, business_id=business_id, asset_type="audio",
                            name="Narration", storage_url=url, mime_type="audio/mpeg", meta={}))
        db.commit()
        return project.id
    finally:
        db.close()


planned: list[str] = []


def _fakes(monkeypatch, rendered: list):
    monkeypatch.setattr(settings, "render_agent_token", TOKEN)
    monkeypatch.setattr(settings, "local_render_clips", 2)
    monkeypatch.setattr(factory_module, "ffmpeg_available", lambda: True)
    monkeypatch.setattr(factory_module, "probe_duration_seconds", lambda path: 90.0)

    def fake_llm(self, **kwargs):
        planned.append(kwargs["prompt"])

        class Result:
            @staticmethod
            def try_json():
                return {
                    "style": "anime screencap, cel shading",
                    "sections": [{"section": 1, "prompts": ["1boy, javanese prince, forest"]}],
                    "motions": [{"section": 2, "index": 0, "motion": "riders charge, dust rises"}],
                }

        return Result(), None

    def fake_render(self, scenes, audio_path, *, aspect_ratio="16:9", output_name="story.mp4"):
        rendered.append(scenes)
        out = Path(get_storage().root) / f"tmp-{uuid.uuid4().hex[:6]}.mp4"
        out.write_bytes(b"mp4")
        return out

    monkeypatch.setattr(ContentFactory, "_run_llm", fake_llm)
    monkeypatch.setattr(MediaService, "render_slideshow", fake_render)
    monkeypatch.setattr(MediaService, "compose_thumbnail", lambda self, path, title: path)
    paid: list[str] = []

    def fake_image(self, prompt, *, business_id, aspect_ratio="16:9", filename_prefix="image", quality=None):
        paid.append(filename_prefix)
        return get_storage().save_bytes(b"png", f"{filename_prefix}.png", subdir="images")

    monkeypatch.setattr(MediaService, "generate_image", fake_image)
    return paid


def test_agent_endpoints_need_the_token(client, monkeypatch):
    monkeypatch.setattr(settings, "render_agent_token", "")
    assert client.post("/api/v1/render-agent/claim", json={}).status_code == 404
    monkeypatch.setattr(settings, "render_agent_token", TOKEN)
    assert client.post("/api/v1/render-agent/claim", json={}).status_code == 401
    wrong = {"Authorization": "Bearer nope"}
    assert client.post("/api/v1/render-agent/claim", json={}, headers=wrong).status_code == 401


def test_start_refuses_while_the_laptop_is_offline(client, owner_headers, business, monkeypatch):
    rendered: list = []
    _fakes(monkeypatch, rendered)
    db = SessionLocal()
    try:
        for agent in db.scalars(select(RenderAgent)):
            db.delete(agent)
        db.commit()
    finally:
        db.close()
    project_id = _project(uuid.UUID(business["id"]))
    response = client.post(f"/api/v1/content/projects/{project_id}/local-render", headers=owner_headers, json={})
    assert response.status_code == 422 and "offline" in response.text


def test_laptop_draws_pictures_then_clips_and_the_video_is_assembled(client, owner_headers, business, monkeypatch):
    rendered: list = []
    paid = _fakes(monkeypatch, rendered)
    agent = {"Authorization": f"Bearer {TOKEN}"}
    project_id = _project(uuid.UUID(business["id"]))

    assert client.post("/api/v1/render-agent/claim", json={"agent": "laptop"}, headers=agent).status_code == 204
    start = client.post(f"/api/v1/content/projects/{project_id}/local-render", headers=owner_headers, json={})
    assert start.status_code == 200, start.text
    progress = start.json()
    assert progress["agent_online"] and progress["images"]["total"] == 3 and progress["clips"]["total"] == 2

    claimed: list[dict] = []
    for _ in range(10):
        response = client.post("/api/v1/render-agent/claim", json={"agent": "laptop"}, headers=agent)
        if response.status_code == 204:
            break
        job = response.json()
        claimed.append(job)
        if job["kind"] == "image":
            assert (job["width"], job["height"]) == (1344, 768)
            if len(claimed) == 1:  # one failure is retried
                fail = client.post(f"/api/v1/render-agent/jobs/{job['id']}/fail", json={"error": "oom"}, headers=agent)
                assert fail.json()["status"] == "pending"
                continue
            body = PNG
        else:
            assert (job["width"], job["height"], job["seconds"]) == (848, 480, 5.0)
            picture = client.get(job["input"], headers=agent)
            assert picture.status_code == 200 and picture.content == PNG
            body = MP4
        done = client.post(f"/api/v1/render-agent/jobs/{job['id']}/complete", content=body, headers=agent)
        assert done.status_code == 200, done.text

    assert any("ANIME" in prompt and '"motions"' in prompt for prompt in planned)
    kinds = [job["kind"] for job in claimed]
    assert kinds[:4] == ["image"] * 4 and kinds[4:] == ["clip", "clip"]  # pictures first, retry included
    assert "1boy, javanese prince, forest, anime screencap" in [job["prompt"] for job in claimed][1:4][1]
    assert "riders charge" in " ".join(job["prompt"] for job in claimed)

    # the last upload finished the batch: the video was assembled from laptop pictures and clips
    assert len(rendered) == 1 and paid == ["thumbnail-base"]  # only the thumbnail came from the provider
    scenes = rendered[0]
    assert len(scenes) == 3 and sum(1 for scene in scenes if scene[2]) == 2
    final = client.get(f"/api/v1/content/projects/{project_id}/local-render", headers=owner_headers).json()
    assert final["project_status"] == "media_ready" and final["images"]["done"] == 3 and final["clips"]["done"] == 2
    db = SessionLocal()
    try:
        video = db.scalar(select(ContentAsset).where(ContentAsset.project_id == project_id,
                                                     ContentAsset.asset_type == "video"))
        assert video.meta["animated_scenes"] == 2 and video.meta["local_pictures"] == 3
    finally:
        db.close()


def test_upload_must_match_the_job_kind(client, owner_headers, business, monkeypatch):
    rendered: list = []
    _fakes(monkeypatch, rendered)
    agent = {"Authorization": f"Bearer {TOKEN}"}
    project_id = _project(uuid.UUID(business["id"]))
    client.post("/api/v1/render-agent/claim", json={}, headers=agent)
    client.post(f"/api/v1/content/projects/{project_id}/local-render", headers=owner_headers, json={})
    job = client.post("/api/v1/render-agent/claim", json={}, headers=agent).json()
    bad = client.post(f"/api/v1/render-agent/jobs/{job['id']}/complete", content=b"<html>", headers=agent)
    assert bad.status_code == 422
    cancelled = client.post(f"/api/v1/content/projects/{project_id}/local-render/cancel", headers=owner_headers)
    assert cancelled.json()["active"] is False


def test_watchdog_gives_up_when_the_laptop_goes_quiet(client, owner_headers, business, monkeypatch):
    rendered: list = []
    _fakes(monkeypatch, rendered)
    agent = {"Authorization": f"Bearer {TOKEN}"}
    project_id = _project(uuid.UUID(business["id"]))
    client.post("/api/v1/render-agent/claim", json={}, headers=agent)
    client.post(f"/api/v1/content/projects/{project_id}/local-render", headers=owner_headers, json={})
    # the video still gets made: pictures from the image provider, no clips
    db = SessionLocal()
    try:
        old = local_module.utcnow() - timedelta(hours=2)
        for row in db.scalars(select(RenderAgent)):
            row.last_seen_at = old
        for job in db.scalars(select(LocalRenderJob).where(LocalRenderJob.project_id == project_id)):
            job.created_at = old
        db.commit()
        assert local_module.LocalRenderService(db).watchdog() == 5
    finally:
        db.close()
    assert len(rendered) == 1 and not any(scene[2] for scene in rendered[0])


def test_slideshow_runs_into_the_clip_from_the_whole_picture(monkeypatch, tmp_path):
    from app.services import media as media_module

    calls: list[list[str]] = []

    def fake_run(command, **kwargs):
        calls.append(command)
        Path(command[-1]).write_bytes(b"x")

        class Done:
            returncode = 0
            stderr = ""

        return Done()

    monkeypatch.setattr(media_module, "ffmpeg_available", lambda: True)
    monkeypatch.setattr(media_module, "probe_duration_seconds", lambda path: 5.0)
    monkeypatch.setattr(media_module.subprocess, "run", fake_run)
    clip = tmp_path / "c.mp4"
    clip.write_bytes(b"mp4")
    MediaService(None).render_slideshow([(tmp_path / "0.png", 12.0, clip), (tmp_path / "1.png", 8.0, None)], tmp_path / "a.mp3")
    joined = [" ".join(c) for c in calls]
    assert len(calls) == 4  # still + clip, one plain scene, the join
    assert "max(1.12-0.12*on/175,1)" in joined[0] and "fade=t=out" not in joined[0]  # 7 s pull-out
    assert str(clip) in joined[1] and "tpad" in joined[1] and calls[1][calls[1].index("-frames:v") + 1] == "125"


def test_claude_5_requests_carry_no_sampling_parameters(monkeypatch):
    from app.services import ai as ai_module

    sent: list[dict] = []

    class FakeResponse:
        status_code = 200

        @staticmethod
        def json():
            return {
                "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": '{"ok": true}'}],
                "usage": {"input_tokens": 1000, "output_tokens": 2000},
                "stop_reason": "end_turn",
            }

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers, json):
            sent.append(json)
            return FakeResponse()

    monkeypatch.setattr(ai_module.httpx, "Client", FakeClient)
    service = ai_module.LLMService(None)
    result = service._anthropic("k", "claude-haiku-5-5", [{"role": "user", "content": "x"}], "sys", 0.4, 3000)
    assert "temperature" not in sent[0] and sent[0]["output_config"] == {"effort": "low"}
    assert sent[0]["max_tokens"] == 7000 and result.try_json() == {"ok": True}
    assert result.cost_usd == Decimal("0.0011")  # 1K in at $0.10/M + 2K out at $0.50/M
    service._anthropic("k", "claude-3-5-haiku-latest", [{"role": "user", "content": "x"}], None, 0.4, 3000)
    assert sent[1]["temperature"] == 0.4 and "output_config" not in sent[1]


def test_image_prompts_go_to_claude_only_when_it_has_a_key(monkeypatch):
    from app.services import ai as ai_module

    monkeypatch.setattr(settings, "visual_planning_provider", "anthropic")
    monkeypatch.setattr(settings, "visual_planning_model", "claude-haiku-5-5")
    db = SessionLocal()
    try:
        factory = ContentFactory(db)
        monkeypatch.setattr(ai_module, "provider_is_configured", lambda db, provider: False)
        assert factory._visual_planner() == {}
        monkeypatch.setattr(ai_module, "provider_is_configured", lambda db, provider: provider == "anthropic")
        assert factory._visual_planner() == {"provider": "anthropic", "model": "claude-haiku-5-5"}
    finally:
        db.close()


def test_busy_gemini_stops_the_start_and_says_when_to_retry(client, owner_headers, business, monkeypatch):
    from app.core.errors import ProviderBusyError
    from app.services import ai as ai_module

    rendered: list = []
    _fakes(monkeypatch, rendered)
    monkeypatch.setattr(settings, "visual_planning_provider", "gemini")
    monkeypatch.setattr(settings, "visual_planning_model", "gemini-4-hydrogen")
    monkeypatch.setattr(settings, "visual_planning_fallback_models", "gemini-3.5-flash-lite")
    monkeypatch.setattr(ai_module, "provider_is_configured", lambda db, provider: True)
    calls: list = []

    def busy_llm(self, **kwargs):
        calls.append((kwargs.get("provider"), kwargs.get("model")))
        raise ProviderBusyError(f"Gemini ({kwargs.get('model')}) sedang penuh. Coba lagi sekitar pukul 10:15 WIB.")

    monkeypatch.setattr(ContentFactory, "_run_llm", busy_llm)
    agent = {"Authorization": f"Bearer {TOKEN}"}
    project_id = _project(uuid.UUID(business["id"]))
    client.post("/api/v1/render-agent/claim", json={}, headers=agent)
    response = client.post(f"/api/v1/content/projects/{project_id}/local-render", headers=owner_headers, json={})
    assert response.status_code == 503 and "Coba lagi sekitar pukul 10:15 WIB" in response.text
    assert "gemini-4-hydrogen" in response.text  # the main model's message
    # the free backup was tried too, and nothing else: no silent switch to a paid model
    assert calls == [("gemini", "gemini-4-hydrogen"), ("gemini", "gemini-3.5-flash-lite")]
    state = client.get(f"/api/v1/content/projects/{project_id}/local-render", headers=owner_headers).json()
    assert state["active"] is False and state["images"]["total"] == 0


def test_gemini_busy_messages_say_when_to_retry():
    from datetime import datetime, timezone

    from app.services.ai import gemini_busy_error

    class Reply:
        def __init__(self, status, body):
            self.status_code, self.body = status, body

        def json(self):
            return self.body

    now = datetime(2026, 12, 7, 2, 0, tzinfo=timezone.utc)  # 09:00 WIB
    overloaded = gemini_busy_error("gemini-4-hydrogen", Reply(503, {"error": {"message": "high demand"}}), now)
    assert "sedang penuh" in overloaded.message and "09:10 WIB." in overloaded.message
    per_minute = gemini_busy_error("gemini-4-hydrogen", Reply(429, {"error": {"details": [
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "37s"}]}}), now)
    assert "per menit" in per_minute.message and per_minute.details["reason"] == "rate_limit"
    daily = gemini_busy_error("gemini-4-hydrogen", Reply(429, {"error": {"details": [
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure",
         "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}}), now)
    # midnight Pacific (PST, UTC-8) = 08:00 UTC = 15:00 WIB the same day
    assert "Jatah harian" in daily.message and "15:00 WIB." in daily.message
    late = gemini_busy_error("gemini-4-hydrogen", Reply(429, {"error": {"details": [
        {"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}}),
        datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc))  # 17:00 WIB, after the reset
    assert "15:00 WIB besok." in late.message


def test_gemini_thinking_models_get_room_to_answer(monkeypatch):
    from app.services import ai as ai_module

    sent: list[dict] = []

    class FakeResponse:
        status_code = 200

        @staticmethod
        def json():
            return {
                "candidates": [{"content": {"parts": [{"text": "plan", "thought": True}, {"text": '{"ok": 1}'}]}}],
                "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5},
            }

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, json):
            sent.append(json)
            return FakeResponse()

    monkeypatch.setattr(ai_module.httpx, "Client", FakeClient)
    service = ai_module.LLMService(None)
    result = service._gemini("k", "gemini-3.8-flash", [{"role": "user", "content": "x"}], None, 0.4, 3000, True)
    assert sent[0]["generationConfig"]["maxOutputTokens"] == 9000 and result.text == '{"ok": 1}'
    service._gemini("k", "gemini-1.5-flash", [{"role": "user", "content": "x"}], None, 0.4, 3000, True)
    assert sent[1]["generationConfig"]["maxOutputTokens"] == 3000


def test_busy_planner_falls_back_to_the_free_backup_model(client, owner_headers, business, monkeypatch):
    from app.core.errors import ProviderBusyError
    from app.services import ai as ai_module

    rendered: list = []
    _fakes(monkeypatch, rendered)
    monkeypatch.setattr(settings, "visual_planning_provider", "gemini")
    monkeypatch.setattr(settings, "visual_planning_model", "gemini-4-hydrogen")
    monkeypatch.setattr(settings, "visual_planning_fallback_models", " gemini-3.5-flash-lite , gemini-4-hydrogen")
    monkeypatch.setattr(ai_module, "provider_is_configured", lambda db, provider: True)
    good = ContentFactory._run_llm
    models: list = []

    def flaky_llm(self, **kwargs):
        models.append(kwargs.get("model"))
        if kwargs.get("model") == "gemini-4-hydrogen":
            raise ProviderBusyError("Gemini (gemini-4-hydrogen) sedang penuh.")
        return good(self, **kwargs)

    monkeypatch.setattr(ContentFactory, "_run_llm", flaky_llm)
    agent = {"Authorization": f"Bearer {TOKEN}"}
    project_id = _project(uuid.UUID(business["id"]))
    client.post("/api/v1/render-agent/claim", json={}, headers=agent)
    response = client.post(f"/api/v1/content/projects/{project_id}/local-render", headers=owner_headers, json={})
    assert response.status_code == 200, response.text
    assert models == ["gemini-4-hydrogen", "gemini-3.5-flash-lite"]
    state = client.get(f"/api/v1/content/projects/{project_id}/local-render", headers=owner_headers).json()
    assert state["active"] is True and state["images"]["total"] > 0
