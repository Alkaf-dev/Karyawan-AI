from __future__ import annotations

import uuid
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.content import ContentAsset, ContentProject, ContentScript
from app.services import content_factory as factory_module
from app.services.budget import BudgetService
from app.services.content_factory import (
    ContentFactory,
    allocate_scene_seconds,
    images_for_seconds,
    narration_text,
    script_sections,
)
from app.services.media import MediaService, image_cost, wrap_title
from app.services.storage import get_storage

BODY = (
    "## 1. Hutan Tarik\n\nRaden Wijaya membuka hutan Tarik.\n\n"
    "[VISUAL] Hutan lebat di Jawa Timur.\n\n"
    "## 2. Pemberontakan\n\nRanggalawe memberontak. Nambi juga.\n\n[VISUAL] Prajurit berkuda.\n"
)


def test_script_sections_keep_visuals_and_full_narration():
    sections = script_sections("Pernahkah kamu bertanya?", BODY, "Subscribe ya.")
    assert [s["title"] for s in sections] == ["Pembuka", "1. Hutan Tarik", "2. Pemberontakan"]
    assert sections[0]["narration"] == "Pernahkah kamu bertanya?"
    assert sections[1]["visual"] == "Hutan lebat di Jawa Timur."
    assert sections[2]["narration"].endswith("Subscribe ya.")
    assert all("VISUAL" not in s["narration"] for s in sections)
    spoken = " ".join(narration_text("Pernahkah kamu bertanya?", BODY, "Subscribe ya.").split())
    assert " ".join(" ".join(s["narration"] for s in sections).split()) == spoken


def test_script_without_headings_is_one_section():
    sections = script_sections("Hook.", "Isi pertama.\n\nIsi kedua.", "CTA.")
    assert len(sections) == 1
    assert sections[0]["narration"].startswith("Hook.") and sections[0]["narration"].endswith("CTA.")


def test_scene_timing_follows_narration_length():
    sections = [{"narration": "a" * 100}, {"narration": "b" * 300}]
    timings = allocate_scene_seconds(sections, 100.0, [1, 3])
    assert timings[0] == [25.0]
    assert [round(t, 2) for t in timings[1][:2]] == [25.0, 25.0]
    assert round(sum(sum(row) for row in timings), 2) == 101.0  # +1s tail so video covers the audio
    assert images_for_seconds(10, 35) == 1 and images_for_seconds(80, 35) == 2 and images_for_seconds(500, 35) == 3


def test_image_cost_and_title_wrap():
    assert image_cost("gpt-image-1-mini", "medium") == Decimal("0.015")
    assert image_cost("gpt-image-1", None) == Decimal("0.25")
    assert image_cost("unknown-model", "low") == Decimal("0.08")
    assert wrap_title("MISTERI KERAJAAN MAJAPAHIT") == ["MISTERI KERAJAAN", "MAJAPAHIT"]
    assert len(wrap_title("satu dua tiga empat lima enam tujuh delapan sembilan", max_chars=8)) == 3


def test_scene_and_concat_commands(tmp_path):
    command = MediaService.scene_command(tmp_path / "0.png", 12.0, 2, tmp_path / "s.mp4")
    vf = command[command.index("-vf") + 1]
    assert "zoompan=z='1.12'" in vf and "d=300:" in vf  # pan motion, 12 s at 25 fps
    assert "scale=1920:1080" in vf and "-an" in command
    assert command[command.index("-frames:v") + 1] == "300"
    joined = MediaService.concat_command(tmp_path / "list.txt", tmp_path / "a.mp3", tmp_path / "out.mp4")
    assert joined[joined.index("-c:v") + 1] == "copy" and "-shortest" in joined


def test_render_slideshow_encodes_each_scene_separately(monkeypatch, tmp_path):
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
    monkeypatch.setattr(media_module.subprocess, "run", fake_run)
    scenes = [(tmp_path / f"{i}.png", 10.0) for i in range(5)]
    output = MediaService(None).render_slideshow(scenes, tmp_path / "a.mp3")
    assert output.exists()
    assert len(calls) == 6  # five scene clips + one join
    assert sum("zoompan" in " ".join(c) for c in calls) == 5


def test_render_story_video_generates_scenes_once_and_reuses_them(client, owner_headers, business, monkeypatch):
    client.put(
        f"/api/v1/businesses/{business['id']}/budgets",
        headers=owner_headers,
        json={"month": BudgetService.current_month(), "total_amount": "5", "ai_budget": "4"},
    )
    business_id = uuid.UUID(business["id"])
    monkeypatch.setattr(settings, "image_model", "gpt-image-1-mini")
    monkeypatch.setattr(settings, "image_quality", "medium")
    monkeypatch.setattr(factory_module, "ffmpeg_available", lambda: True)
    monkeypatch.setattr(factory_module, "probe_duration_seconds", lambda path: 90.0)
    generated: list[str] = []

    def fake_generate_image(self, prompt, *, business_id, aspect_ratio="16:9", filename_prefix="image", quality=None):
        generated.append(prompt)
        BudgetService(self.db).record_ai_spend(business_id, Decimal("0.015"), reason="image_generation")
        return get_storage().save_bytes(b"png", f"{filename_prefix}.png", subdir="images")

    rendered: list[list[tuple[Path, float]]] = []

    def fake_render(self, scenes, audio_path, *, aspect_ratio="16:9", output_name="story.mp4"):
        rendered.append(scenes)
        out = Path(get_storage().root) / f"tmp-{uuid.uuid4().hex[:6]}.mp4"
        out.write_bytes(b"mp4")
        return out

    def fake_llm(self, **kwargs):
        class Result:
            @staticmethod
            def try_json():
                return {
                    "style": "oil painting",
                    "thumbnail": "A king on a throne",
                    "sections": [{"section": 0, "prompts": ["Misty dawn over a Javanese forest"]}],
                }

        return Result(), None

    monkeypatch.setattr(MediaService, "generate_image", fake_generate_image)
    monkeypatch.setattr(MediaService, "render_slideshow", fake_render)
    monkeypatch.setattr(MediaService, "compose_thumbnail", lambda self, path, title: path)
    monkeypatch.setattr(ContentFactory, "_run_llm", fake_llm)

    db = SessionLocal()
    try:
        project = ContentProject(business_id=business_id, title="Misteri Majapahit: Kejayaan", status="script_ready")
        db.add(project)
        db.flush()
        db.add(ContentScript(project_id=project.id, business_id=business_id, hook="Hook.", body=BODY, cta="CTA."))
        url, _ = get_storage().save_bytes(b"mp3", "narration.mp3", subdir="audio")
        db.add(ContentAsset(project_id=project.id, business_id=business_id, asset_type="audio",
                            name="Narration", storage_url=url, mime_type="audio/mpeg", meta={}))
        db.commit()

        factory = ContentFactory(db)
        video = factory.render_video(db.get(factory_module.Business, business_id), project)
        assert video.asset_type == "video" and video.meta["scenes"] == 3
        assert video.meta["new_images"] == 3
        assert len(generated) == 4  # three scenes + one thumbnail
        assert generated[0].startswith("Misty dawn over a Javanese forest Style: oil painting.")
        assert "No text" in generated[0]
        assert round(sum(seconds for _, seconds in rendered[0]), 2) == 91.0
        thumbs = db.scalars(select(ContentAsset).where(ContentAsset.project_id == project.id,
                                                       ContentAsset.asset_type == "thumbnail")).all()
        assert len(thumbs) == 1 and thumbs[0].meta["title_text"] == "Misteri Majapahit"
        assert Decimal(video.meta["ai_spend_usd"]) == Decimal("0.060000")

        again = factory.render_video(db.get(factory_module.Business, business_id), project)
        assert len(generated) == 4  # nothing paid twice
        assert again.meta["new_images"] == 0 and len(rendered[1]) == 3
    finally:
        db.close()


def test_generate_seo_appends_real_chapters(client, owner_headers, business, monkeypatch):
    business_id = uuid.UUID(business["id"])
    prompts: list[str] = []

    def fake_llm(self, **kwargs):
        prompts.append(kwargs["prompt"])

        class Result:
            @staticmethod
            def try_json():
                return {"titles": ["Judul"], "description": "Ringkasan video.", "tags": ["sejarah"],
                        "hashtags": ["sejarah indonesia"]}

        return Result(), None

    monkeypatch.setattr(ContentFactory, "_run_llm", fake_llm)
    db = SessionLocal()
    try:
        project = ContentProject(business_id=business_id, title="Majapahit", status="script_ready")
        db.add(project)
        db.flush()
        db.add(ContentScript(project_id=project.id, business_id=business_id, hook="Hook pembuka.", body=BODY, cta="CTA."))
        db.add(ContentAsset(project_id=project.id, business_id=business_id, asset_type="audio", name="n",
                            storage_url="/media/audio/x.mp3", mime_type="audio/mpeg", meta={"duration_seconds": 120}))
        db.commit()
        data = ContentFactory(db).generate_seo(db.get(factory_module.Business, business_id), project)
        assert "Hutan Tarik" in prompts[0] and "VISUAL" not in prompts[0]
        assert [c["timestamp"] for c in data["chapters"]][0] == "00:00"
        assert [c["title"] for c in data["chapters"]] == ["Pembuka", "Hutan Tarik", "Pemberontakan"]
        assert data["youtube_description"].startswith("Ringkasan video.\n\n00:00 Pembuka")
        assert data["youtube_description"].endswith("#sejarahindonesia")
    finally:
        db.close()
