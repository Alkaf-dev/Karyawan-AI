from __future__ import annotations

import uuid
from pathlib import Path

from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.content import ContentAsset, ContentProject, ContentScript
from app.services import content_factory as factory_module
from app.services.content_factory import ContentFactory
from app.services.media import MediaService
from app.services.shorts import (
    ShortsService,
    build_ass,
    caption_chunks,
    parse_pauses,
    scene_portions,
    sentence_timeline,
    snap_to_pause,
)
from app.services.storage import get_storage

SENTENCE = "Kapal-kapal dagang dari India dan Tiongkok berlabuh di pelabuhan yang ramai setiap musim angin. "
BODY = "\n\n".join(
    f"## {n}. Bagian {n}\n\n" + SENTENCE * 6 + f"\n\n[VISUAL] Pelabuhan {n}." for n in range(1, 5)
)
DURATION = 240.0


def _setup(business_id: uuid.UUID, monkeypatch, *, with_video: bool = True) -> uuid.UUID:
    monkeypatch.setattr(factory_module, "ffmpeg_available", lambda: True)
    monkeypatch.setattr(factory_module, "probe_duration_seconds", lambda path: DURATION)
    db = SessionLocal()
    try:
        project = ContentProject(business_id=business_id, title="Sriwijaya", status="media_ready")
        db.add(project)
        db.flush()
        db.add(ContentScript(project_id=project.id, business_id=business_id, hook="Hook kuat.", body=BODY, cta="Subscribe."))
        storage = get_storage()
        url, _ = storage.save_bytes(b"mp3", "narration.mp3", subdir="audio")
        db.add(ContentAsset(project_id=project.id, business_id=business_id, asset_type="audio", name="Narration",
                            storage_url=url, mime_type="audio/mpeg", meta={}))
        db.commit()
        layout = ContentFactory(db).scene_layout(project)
        for row in layout["keys"]:
            for key in row:
                picture, _ = storage.save_bytes(b"png", "scene.png", subdir="images")
                db.add(ContentAsset(project_id=project.id, business_id=business_id, asset_type="image",
                                    name=key, storage_url=picture, mime_type="image/png",
                                    meta={"scene_key": key, "local_render": True}))
        clip_key = layout["keys"][2][0]
        clip, _ = storage.save_bytes(b"mp4", "clip.mp4", subdir="clips")
        db.add(ContentAsset(project_id=project.id, business_id=business_id, asset_type="clip", name="clip",
                            storage_url=clip, mime_type="video/mp4", meta={"scene_key": clip_key, "local_render": True}))
        if with_video:
            video, _ = storage.save_bytes(b"mp4", "story.mp4", subdir="videos")
            db.add(ContentAsset(project_id=project.id, business_id=business_id, asset_type="video", name="Video",
                                storage_url=video, mime_type="video/mp4", meta={}))
        db.commit()
        return project.id
    finally:
        db.close()


def _fake_render(monkeypatch) -> dict:
    seen: dict = {"portions": [], "commands": []}

    def fake_clips(self, scenes, folder, *, width, height):
        seen["portions"].append(list(scenes))
        part = Path(folder) / "scene000.mp4"
        part.write_bytes(b"mp4")
        return [part]

    def fake_ffmpeg(self, command, expected, timeout):
        seen["commands"].append(command)
        Path(expected).write_bytes(b"mp4")

    monkeypatch.setattr(MediaService, "render_scene_clips", fake_clips)
    monkeypatch.setattr(MediaService, "_run_ffmpeg", fake_ffmpeg)
    monkeypatch.setattr(ShortsService, "_pauses", staticmethod(lambda path: []))
    return seen


def _planner(monkeypatch, reply=None, busy: bool = False) -> list:
    from app.core.errors import ProviderBusyError
    from app.services import ai as ai_module

    monkeypatch.setattr(settings, "visual_planning_provider", "gemini")
    monkeypatch.setattr(settings, "visual_planning_model", "gemini-4-hydrogen")
    monkeypatch.setattr(settings, "visual_planning_fallback_models", "")
    monkeypatch.setattr(ai_module, "provider_is_configured", lambda db, provider: True)
    calls: list = []

    def fake_llm(self, **kwargs):
        calls.append((kwargs.get("provider"), kwargs.get("model"), kwargs.get("task_type")))
        if busy:
            raise ProviderBusyError("Gemini penuh.")

        class Result:
            @staticmethod
            def try_json():
                return reply

        return Result(), None

    monkeypatch.setattr(ContentFactory, "_run_llm", fake_llm)
    return calls


# ------------------------------------------------------------------ helpers
def test_sentences_split_the_narration_time_in_order():
    sections = [{"title": "", "visual": "", "narration": "Satu dua tiga. Empat lima!"},
                {"title": "", "visual": "", "narration": "Enam tujuh delapan?"}]
    sentences = sentence_timeline(sections, 30.0)
    assert [s["text"] for s in sentences] == ["Satu dua tiga.", "Empat lima!", "Enam tujuh delapan?"]
    assert sentences[0]["start"] == 0 and abs(sentences[-1]["end"] - 30.0) < 0.01
    assert all(a["end"] <= b["start"] + 1e-6 for a, b in zip(sentences, sentences[1:]))
    assert [s["section"] for s in sentences] == [0, 0, 1]


def test_cuts_move_into_the_narrators_pauses():
    pauses = parse_pauses(
        "[silencedetect @ 0x1] silence_start: 9.80\n[silencedetect @ 0x1] silence_end: 10.40 | silence_duration: 0.6\n"
        "[silencedetect @ 0x1] silence_start: 30.1\n[silencedetect @ 0x1] silence_end: 30.8 | silence_duration: 0.7\n"
        "[silencedetect @ 0x1] silence_start: 11.0\n[silencedetect @ 0x1] silence_end: 11.3 | silence_duration: 0.3\n"
    )
    assert pauses == [(9.8, 10.4), (30.1, 30.8), (11.0, 11.3)]
    # a comma's short breath (11.0) is nearer, but the cut goes to the pause between sentences
    assert abs(snap_to_pause(11.5, pauses, is_start=True) - 10.28) < 1e-6  # just before the voice resumes
    assert abs(snap_to_pause(29.0, pauses, is_start=False) - 30.35) < 1e-6  # just after the voice stops
    assert snap_to_pause(50.0, pauses, is_start=True) == 50.0  # no pause near: unchanged
    assert snap_to_pause(0.2, pauses, is_start=True) == 0.0  # the narration's start stays put


def test_scene_portions_keep_clips_and_merge_slivers():
    pic = [Path(f"p{i}.png") for i in range(3)]
    clip = Path("c.mp4")
    scenes = [
        {"start": 0, "end": 10, "picture": pic[0], "clip": None},
        {"start": 10, "end": 20, "picture": pic[1], "clip": clip},
        {"start": 20, "end": 30, "picture": pic[2], "clip": None},
    ]
    merged = [(p, round(sec, 3), c) for p, sec, c in scene_portions(scenes, 5, 20.4)]
    assert merged == [(pic[0], 5, None), (pic[1], 10.4, clip)]  # the 0.4 s sliver joins the clip scene
    assert scene_portions(scenes, 12, 18) == [(pic[1], 6, None)]  # the clip plays only at its scene's end
    # a scene that would only flash by at the start is skipped: the next picture opens the Short
    assert scene_portions(scenes, 8, 18) == [(pic[1], 10, None)]
    assert scene_portions(scenes, 8, 9.5) == [(pic[0], 1.5, None)]  # unless it is the only one


def test_subtitles_show_the_hook_captions_and_the_full_video_call():
    sentences = [{"text": "Sriwijaya menguasai Selat Malaka selama berabad-abad lamanya.", "start": 10, "end": 16},
                 {"text": "Kapal {asing} wajib singgah.", "start": 16, "end": 20}]
    ass = build_ass("Penguasa Selat", sentences, 10.0)
    assert "Hook,,0,0,0,,Penguasa Selat" in ass and "Video lengkapnya ada di channel ini" in ass
    assert "{asing}" not in ass and "(asing)" in ass
    assert ",Caption,,0,0,0,,Sriwijaya menguasai Selat" in ass
    assert all(len(chunk) <= 26 for chunk in caption_chunks(sentences[0]["text"]))


# --------------------------------------------------------------------- flow
def test_shorts_are_cut_from_the_planners_moments(client, owner_headers, business, monkeypatch):
    seen = _fake_render(monkeypatch)
    calls = _planner(monkeypatch, {"shorts": [
        {"start": 6, "end": 9, "title": "Pelabuhan Teramai di Asia", "hook": "Pelabuhan paling ramai!",
         "description": "Kenapa kapal asing singgah.", "hashtags": ["sejarah", "#sriwijaya"]},
        {"start": 12, "end": 15, "title": "Angin Musim", "hook": "Rahasia angin musim"},
        {"start": 7, "end": 8, "title": "Overlap"},  # overlaps the first: dropped
    ]})
    project_id = _setup(uuid.UUID(business["id"]), monkeypatch)
    response = client.post(f"/api/v1/content/projects/{project_id}/shorts", headers=owner_headers, json={"count": 2})
    assert response.status_code == 200, response.text
    shorts = client.get(f"/api/v1/content/projects/{project_id}/shorts", headers=owner_headers).json()
    assert [s["title"] for s in shorts] == ["Pelabuhan Teramai di Asia", "Angin Musim"]
    assert all(s["status"] == "ready" and s["url"].startswith("/media/shorts/") for s in shorts)
    assert shorts[0]["picked_by"] == "planner"
    assert "#shorts #sejarah #sriwijaya" in shorts[0]["description"]
    assert 20 <= shorts[0]["seconds"] <= 58
    assert calls == [("gemini", "gemini-4-hydrogen", "shorts_planning")]  # the free planner only
    compose = seen["commands"][-1]
    assert "[1:a]afade" in " ".join(compose) and "subtitles=" in " ".join(compose)
    assert all(portions for portions in seen["portions"])
    # the long video is still the project's video; Shorts are their own asset type
    db = SessionLocal()
    try:
        types = set(db.scalars(select(ContentAsset.asset_type).where(ContentAsset.project_id == project_id)))
        assert {"video", "short"} <= types
    finally:
        db.close()

    # rendering the same moments again replaces each file and keeps the titles
    db = SessionLocal()
    try:
        old_urls = {s["url"] for s in shorts}
        assert ShortsService(db).rerender(db.get(ContentProject, project_id)) == 2
    finally:
        db.close()
    again = client.get(f"/api/v1/content/projects/{project_id}/shorts", headers=owner_headers).json()
    assert [s["title"] for s in again] == ["Pelabuhan Teramai di Asia", "Angin Musim"]
    assert all(s["status"] == "ready" for s in again) and not old_urls & {s["url"] for s in again}
    storage = get_storage()
    assert not any(factory_module._local_path_from_url(storage, url).exists() for url in old_urls)

    # making them again replaces the set
    client.post(f"/api/v1/content/projects/{project_id}/shorts", headers=owner_headers, json={"count": 2})
    assert len(client.get(f"/api/v1/content/projects/{project_id}/shorts", headers=owner_headers).json()) == 2


def test_busy_planner_picks_animated_sections_without_a_paid_model(client, owner_headers, business, monkeypatch):
    _fake_render(monkeypatch)
    calls = _planner(monkeypatch, busy=True)
    project_id = _setup(uuid.UUID(business["id"]), monkeypatch)
    response = client.post(f"/api/v1/content/projects/{project_id}/shorts", headers=owner_headers, json={"count": 3})
    assert response.status_code == 200, response.text
    shorts = response.json()
    assert len(shorts) == 3 and all(s["picked_by"] == "auto" for s in shorts)
    assert all(s["status"] == "ready" for s in client.get(
        f"/api/v1/content/projects/{project_id}/shorts", headers=owner_headers).json())
    assert any(s["title"] == "Bagian 3" for s in shorts)  # the section with the animated scene
    assert calls == [("gemini", "gemini-4-hydrogen", "shorts_planning")]


def test_shorts_need_the_long_video_first(client, owner_headers, business, monkeypatch):
    _fake_render(monkeypatch)
    _planner(monkeypatch, {"shorts": []})
    project_id = _setup(uuid.UUID(business["id"]), monkeypatch, with_video=False)
    response = client.post(f"/api/v1/content/projects/{project_id}/shorts", headers=owner_headers, json={})
    assert response.status_code in (400, 422) and "video panjangnya dulu" in response.text


def test_a_failed_short_keeps_its_reason(client, owner_headers, business, monkeypatch):
    _fake_render(monkeypatch)
    _planner(monkeypatch, busy=True)

    def broken(self, command, expected, timeout):
        raise RuntimeError("ffmpeg exploded")

    monkeypatch.setattr(MediaService, "_run_ffmpeg", broken)
    project_id = _setup(uuid.UUID(business["id"]), monkeypatch)
    client.post(f"/api/v1/content/projects/{project_id}/shorts", headers=owner_headers, json={"count": 1})
    shorts = client.get(f"/api/v1/content/projects/{project_id}/shorts", headers=owner_headers).json()
    assert shorts[0]["status"] == "failed" and "ffmpeg exploded" in shorts[0]["error"]
    # a failed set does not block making a new one
    again = client.post(f"/api/v1/content/projects/{project_id}/shorts", headers=owner_headers, json={"count": 1})
    assert again.status_code == 200
