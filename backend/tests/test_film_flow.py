from __future__ import annotations


def _make_series(client, owner_headers, business, title="Sirah"):
    return client.post(
        "/api/v1/films/series",
        headers=owner_headers,
        json={"business_id": business["id"], "title": title},
    )


def test_new_series_has_the_frame_characters(client, owner_headers, business, other_user):
    from app.services.film_service import DEFAULT_STYLE

    response = _make_series(client, owner_headers, business)
    assert response.status_code in (200, 201), response.text
    body = response.json()
    assert [c["key"] for c in body["characters"]] == ["UMAR", "KAKEK"]
    assert all(c["kind"] == "frame" for c in body["characters"])
    assert body["style"] == DEFAULT_STYLE
    assert body["plan_status"] == "none"

    listing = client.get(f"/api/v1/films/series?business_id={business['id']}", headers=owner_headers)
    assert listing.status_code == 200
    assert listing.json()[0]["episodes"] == []

    denied = client.get(
        f"/api/v1/films/series?business_id={business['id']}", headers=other_user["headers"]
    )
    assert denied.status_code in (403, 404)
    denied_post = client.post(
        "/api/v1/films/series",
        headers=other_user["headers"],
        json={"business_id": business["id"], "title": "x"},
    )
    assert denied_post.status_code in (403, 404)


def test_character_key_must_be_unique_per_series(client, owner_headers, business):
    series = _make_series(client, owner_headers, business).json()
    url = f"/api/v1/films/series/{series['id']}/characters"
    ok = client.post(
        url, headers=owner_headers,
        json={"key": "PEDAGANG", "name": "Pedagang", "kind": "ordinary", "description": "man"},
    )
    assert ok.status_code in (200, 201), ok.text
    dup = client.post(
        url, headers=owner_headers,
        json={"key": "UMAR", "name": "Umar 2", "kind": "ordinary", "description": "boy"},
    )
    assert dup.status_code == 422


def test_forbidden_names_cannot_be_added_as_characters(client, owner_headers, business):
    series = _make_series(client, owner_headers, business).json()
    url = f"/api/v1/films/series/{series['id']}/characters"
    for body in (
        {"key": "NABI_IBRAHIM", "name": "Tokoh", "kind": "companion", "description": "man"},
        {"key": "TOKOH", "name": "Ismail", "kind": "companion", "description": "man"},
        {"key": "TOKOH", "name": "Tokoh", "kind": "companion", "description": "the Prophet Muhammad in white"},
    ):
        assert client.post(url, headers=owner_headers, json=body).status_code == 422


# ------------------------------------------------------------- approval (Task 5)

import uuid  # noqa: E402

from sqlalchemy import select  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.models.film import FilmCharacter, FilmEpisode, FilmPlanItem, FilmShot  # noqa: E402
from test_film_script import (  # noqa: E402
    _approved_series,
    _clean_run,
    _episode,
    _fake,
    _next,
    _part,
    prompts,
    queue,
)


def _drafted(client, owner_headers, business, monkeypatch, n=3):
    _fake(monkeypatch, _clean_run())
    series = _approved_series(client, owner_headers, business, n=n)
    episode = _next(client, owner_headers, series["id"]).json()
    return series, episode


def _approve(client, owner_headers, episode_id):
    return client.post(f"/api/v1/films/episodes/{episode_id}/approve", headers=owner_headers)


def _set_shot(episode_id, number, **fields):
    db = SessionLocal()
    try:
        shot = db.scalar(
            select(FilmShot).where(FilmShot.episode_id == uuid.UUID(episode_id), FilmShot.number == number)
        )
        for k, v in fields.items():
            setattr(shot, k, v)
        db.commit()
    finally:
        db.close()


def test_approve_marks_every_shot_and_records_who(client, owner_headers, business, monkeypatch):
    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    queue.extend(_clean_run())
    response = _approve(client, owner_headers, episode["id"])
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "approved"
    body = _episode(client, owner_headers, episode["id"])
    assert len(body["shots"]) == 38 and all(s["approval"] == "approved" for s in body["shots"])
    assert all(s["flow_prompt"] for s in body["shots"])
    db = SessionLocal()
    try:
        row = db.get(FilmEpisode, uuid.UUID(episode["id"]))
        assert row.approved_by_user_id is not None and row.approved_at is not None
        from app.models.user import AuditLog

        assert db.scalar(select(AuditLog).where(AuditLog.entity_id == episode["id"]))
    finally:
        db.close()
    assert _approve(client, owner_headers, episode["id"]).status_code == 422


def test_approving_episode_one_writes_episode_two(client, owner_headers, business, monkeypatch):
    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    queue.extend(_clean_run())
    assert _approve(client, owner_headers, episode["id"]).status_code == 200
    sid = uuid.UUID(series["id"])
    db = SessionLocal()
    try:
        eps = db.scalars(select(FilmEpisode).where(FilmEpisode.series_id == sid).order_by(FilmEpisode.number)).all()
        assert [e.number for e in eps] == [1, 2]
        assert eps[1].status == "needs_approval"
        second, project_id = str(eps[1].id), eps[1].project_id
        item = db.scalar(select(FilmPlanItem).where(FilmPlanItem.series_id == sid, FilmPlanItem.position == 3))
        third = FilmEpisode(
            series_id=sid, business_id=uuid.UUID(business["id"]), project_id=project_id,
            plan_item_id=item.id, number=3, title="E3", status="drafting",
        )
        db.add(third)
        db.flush()
        item.episode_id = third.id
        db.commit()
    finally:
        db.close()
    # episode 3 is already drafting: approving episode 2 must not create another
    assert _approve(client, owner_headers, second).status_code == 200
    db = SessionLocal()
    try:
        assert len(db.scalars(select(FilmEpisode).where(FilmEpisode.series_id == sid)).all()) == 3
    finally:
        db.close()


def test_missing_reference_blocks_approval(client, owner_headers, business, monkeypatch):
    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    _set_shot(episode["id"], 5, narration="Cerita ini [PERLU RUJUKAN] benar.")
    response = _approve(client, owner_headers, episode["id"])
    assert response.status_code == 422
    assert "[PERLU RUJUKAN]" in response.text and "5" in response.text
    assert _episode(client, owner_headers, episode["id"])["status"] == "needs_approval"


def test_reject_rewrites_only_the_noted_shots(client, owner_headers, business, monkeypatch):
    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    before = {s["number"]: s for s in _episode(client, owner_headers, episode["id"])["shots"]}
    fixed = [
        {**_part(3, 1, False)["shots"][0], "narration": "Versi baru tiga."},
        {**_part(7, 1, False)["shots"][0], "narration": "Versi baru tujuh."},
    ]
    queue.append({"shots": fixed})
    calls = len(prompts)
    response = client.post(
        f"/api/v1/films/episodes/{episode['id']}/reject",
        headers=owner_headers,
        json={"notes": {"3": "Terlalu gelap", "7": "Tambahkan unta"}},
    )
    assert response.status_code == 200, response.text
    assert len(prompts) == calls + 1
    p = prompts[-1]
    assert "Terlalu gelap" in p and "Tambahkan unta" in p and "Shot 3" in p and "Shot 7" in p
    body = _episode(client, owner_headers, episode["id"])
    assert body["status"] == "needs_approval"
    after = {s["number"]: s for s in body["shots"]}
    assert after[3]["narration"] == "Versi baru tiga." and after[7]["narration"] == "Versi baru tujuh."
    assert after[3]["approval"] == after[7]["approval"] == "needs_approval"
    for n in before:
        if n not in (3, 7):
            assert after[n]["narration"] == before[n]["narration"]


def test_failed_rewrite_keeps_shots_marked_and_reports(client, owner_headers, business, monkeypatch):
    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    bad = {"shots": [{**_part(3, 1, False)["shots"][0], "characters": ["UMAR"]}]}
    queue.extend([bad, bad, bad])
    response = client.post(
        f"/api/v1/films/episodes/{episode['id']}/reject", headers=owner_headers, json={"notes": {"3": "x"}}
    )
    assert response.status_code == 422
    body = _episode(client, owner_headers, episode["id"])
    assert body["status"] == "needs_approval" and len(body["shots"]) == 38
    assert [s["approval"] for s in body["shots"] if s["number"] == 3] == ["rewrite_requested"]
    assert _approve(client, owner_headers, episode["id"]).status_code == 422


def test_editing_dialogue_after_approval_needs_reapproval(client, owner_headers, business, monkeypatch):
    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    queue.extend(_clean_run())
    assert _approve(client, owner_headers, episode["id"]).status_code == 200
    shots = {s["number"]: s for s in _episode(client, owner_headers, episode["id"])["shots"]}
    edit = client.patch(
        f"/api/v1/films/shots/{shots[5]['id']}",
        headers=owner_headers,
        json={"dialogue": {"speaker": "ABU_BAKR", "tone": "calm", "line": "Kita berangkat sekarang."}},
    )
    assert edit.status_code == 200, edit.text
    assert edit.json()["approval"] == "needs_approval" and edit.json()["flow_prompt"] is None
    free = client.patch(
        f"/api/v1/films/shots/{shots[6]['id']}", headers=owner_headers, json={"camera": "slow pan left"}
    )
    assert free.status_code == 200 and free.json()["approval"] == "approved"
    after = {s["number"]: s for s in _episode(client, owner_headers, episode["id"])["shots"]}
    assert after[5]["flow_prompt"] is None and after[6]["flow_prompt"]
    again = client.post(f"/api/v1/films/shots/{shots[5]['id']}/approve", headers=owner_headers)
    assert again.status_code == 200 and again.json()["approval"] == "approved"
    assert client.post(f"/api/v1/films/shots/{shots[5]['id']}/approve", headers=owner_headers).status_code == 422


def test_edit_cannot_put_the_prophet_on_screen(client, owner_headers, business, monkeypatch):
    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    shot = _episode(client, owner_headers, episode["id"])["shots"][4]
    for frame in ("Nabi stands on the hill", "Hajar runs between the hills"):
        r = client.patch(f"/api/v1/films/shots/{shot['id']}", headers=owner_headers, json={"start_frame": frame})
        assert r.status_code == 422, r.text


def test_null_unknown_keys_and_viewer_are_refused(client, owner_headers, business, monkeypatch, other_user):
    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    shot = _episode(client, owner_headers, episode["id"])["shots"][4]
    url = f"/api/v1/films/shots/{shot['id']}"
    for key in ("camera", "start_frame", "location", "narration", "ambience", "actions"):
        assert client.patch(url, headers=owner_headers, json={key: None}).status_code == 422, key
    assert client.patch(url, headers=owner_headers, json={"bogus": "x"}).status_code == 422
    assert client.patch(url, headers=owner_headers, json={"narration": ""}).status_code == 200
    assert client.patch(url, headers=owner_headers, json={"dialogue": None}).status_code == 200
    after = _episode(client, owner_headers, episode["id"])["shots"][4]
    assert after["camera"] == shot["camera"] and after["start_frame"] == shot["start_frame"]
    denied = client.post(f"/api/v1/films/episodes/{episode['id']}/approve", headers=other_user["headers"])
    assert denied.status_code in (403, 404)  # the viewer user has no access to this business (hidden as 404)


# ------------------------------------------------------------- pictures on the laptop (Task 6)

from datetime import timedelta  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.models.base import utcnow  # noqa: E402
from app.models.content import ContentAsset, ContentProject  # noqa: E402
from app.models.local_render import LocalRenderJob, RenderAgent  # noqa: E402
from app.services.local_render import LocalRenderService  # noqa: E402

AGENT_TOKEN = "agent-test-token-0123456789"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_film_jobs(client):  # client: the app has made the tables
    """The test database is shared: film picture jobs must not leak into other tests' claims."""

    def wipe():
        db = SessionLocal()
        try:
            for job in db.scalars(select(LocalRenderJob).where(LocalRenderJob.style == "film3d")):
                db.delete(job)
            db.commit()
        finally:
            db.close()

    wipe()
    yield
    wipe()


def _approved_episode(client, owner_headers, business, monkeypatch, pictures=True):
    monkeypatch.setattr(settings, "render_agent_token", AGENT_TOKEN)
    monkeypatch.setattr(settings, "film_laptop_pictures", pictures)
    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    queue.extend(_clean_run())
    assert _approve(client, owner_headers, episode["id"]).status_code == 200
    return series, episode


def _film_jobs(episode_id):
    db = SessionLocal()
    try:
        project_id = db.get(FilmEpisode, uuid.UUID(episode_id)).project_id
        return list(
            db.scalars(
                select(LocalRenderJob).where(LocalRenderJob.project_id == project_id, LocalRenderJob.style == "film3d")
            )
        )
    finally:
        db.close()


def test_approval_queues_sheets_and_frames(client, owner_headers, business, monkeypatch):
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch)
    jobs = _film_jobs(episode["id"])
    assert len(jobs) == 41  # 38 shots + UMAR, KAKEK, ABU_BAKR
    assert all(j.kind == "image" and j.status == "pending" and (j.width, j.height) == (1344, 768) for j in jobs)
    assert sum(j.scene_key.startswith("film-sheet:") for j in jobs) == 3
    keys = {str(j.id): j.scene_key for j in jobs}
    agent = {"Authorization": f"Bearer {AGENT_TOKEN}"}
    shot_key = ""
    while not shot_key:
        claimed = client.post("/api/v1/render-agent/claim", json={"styles": ["anime", "film3d"]}, headers=agent).json()
        assert claimed["style"] == "film3d" and (claimed["width"], claimed["height"]) == (1344, 768)
        done = client.post(f"/api/v1/render-agent/jobs/{claimed['id']}/complete", content=PNG, headers=agent)
        assert done.status_code == 200, done.text
        if keys[claimed["id"]].startswith("film-shot:"):
            shot_key = keys[claimed["id"]]
    db = SessionLocal()
    try:
        shot = db.get(FilmShot, uuid.UUID(shot_key.split(":", 1)[1]))
        assert shot.frame_asset_id is not None
        asset = db.get(ContentAsset, shot.frame_asset_id)
        assert asset.name == "Film picture (laptop)" and asset.meta["model"] == "film3d"
        project_id = db.get(FilmEpisode, uuid.UUID(episode["id"])).project_id
        assert db.get(ContentProject, project_id).status != "assembling"
        assert not db.scalars(
            select(ContentAsset).where(ContentAsset.project_id == project_id, ContentAsset.asset_type == "video")
        ).all()
        assert any(c.sheet_asset_id for c in db.scalars(select(FilmCharacter)))
    finally:
        db.close()


def test_watchdog_leaves_film_jobs_waiting(client, owner_headers, business, monkeypatch):
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch)
    db = SessionLocal()
    try:
        db.add(RenderAgent(name="old-laptop", last_seen_at=utcnow()))
        db.flush()
        for agent in db.scalars(select(RenderAgent)):
            agent.last_seen_at = utcnow() - timedelta(hours=3)
        for job in db.scalars(select(LocalRenderJob).where(LocalRenderJob.style == "film3d")):
            job.created_at = utcnow() - timedelta(hours=2)
        db.commit()
        assert LocalRenderService(db).watchdog() == 0
        rows = list(db.scalars(select(LocalRenderJob).where(LocalRenderJob.style == "film3d")))
        assert rows and all(j.status == "pending" for j in rows)
    finally:
        db.close()


def test_redraw_replaces_the_picture(client, owner_headers, business, monkeypatch):
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch)
    key = next(j.scene_key for j in _film_jobs(episode["id"]) if j.scene_key.startswith("film-shot:"))
    shot_id = key.split(":", 1)[1]
    db = SessionLocal()
    try:
        asset = ContentAsset(
            project_id=db.get(FilmEpisode, uuid.UUID(episode["id"])).project_id, business_id=uuid.UUID(business["id"]),
            asset_type="image", name="x", storage_url="/x.png", mime_type="image/png", meta={},
        )
        db.add(asset)
        db.flush()
        db.get(FilmShot, uuid.UUID(shot_id)).frame_asset_id = asset.id
        db.commit()
    finally:
        db.close()
    response = client.post(f"/api/v1/films/shots/{shot_id}/redraw", headers=owner_headers)
    assert response.status_code == 200, response.text
    mine = [j for j in _film_jobs(episode["id"]) if j.scene_key == key]
    assert len([j for j in mine if j.status in ("pending", "claimed")]) == 1
    assert any(j.status == "failed" and j.error == "Diganti gambar baru" for j in mine)
    db = SessionLocal()
    try:
        assert db.get(FilmShot, uuid.UUID(shot_id)).frame_asset_id is None
    finally:
        db.close()
    umar = next(c for c in series["characters"] if c["key"] == "UMAR")
    assert client.post(f"/api/v1/films/characters/{umar['id']}/redraw", headers=owner_headers).status_code == 200


def test_claim_only_returns_styles_the_laptop_offers(client, owner_headers, business, monkeypatch):
    _approved_episode(client, owner_headers, business, monkeypatch)
    agent = {"Authorization": f"Bearer {AGENT_TOKEN}"}
    assert client.post("/api/v1/render-agent/claim", json={}, headers=agent).status_code == 204
    assert client.post("/api/v1/render-agent/claim", json={"styles": ["anime"]}, headers=agent).status_code == 204
    got = client.post("/api/v1/render-agent/claim", json={"styles": ["anime", "film3d"]}, headers=agent)
    assert got.status_code == 200 and got.json()["style"] == "film3d"


def test_failed_pictures_can_be_queued_again(client, owner_headers, business, monkeypatch):
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch)
    jobs = _film_jobs(episode["id"])
    db = SessionLocal()
    try:
        victim = db.get(LocalRenderJob, jobs[0].id)
        key = victim.scene_key
        victim.status = "failed"
        db.commit()
    finally:
        db.close()
    response = client.post(f"/api/v1/films/episodes/{episode['id']}/pictures", headers=owner_headers)
    assert response.status_code == 200 and response.json() == {"queued": 1}
    assert len([j for j in _film_jobs(episode["id"]) if j.scene_key == key and j.status == "pending"]) == 1
    assert client.post(f"/api/v1/films/episodes/{episode['id']}/pictures", headers=owner_headers).json() == {"queued": 0}


def test_redraw_needs_an_approved_shot(client, owner_headers, business, monkeypatch):
    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    shot = _episode(client, owner_headers, episode["id"])["shots"][0]
    assert client.post(f"/api/v1/films/shots/{shot['id']}/redraw", headers=owner_headers).status_code == 422


# ------------------------------------------------------------- Flow pack, quota, clips (Task 7)

from datetime import date, datetime, timezone  # noqa: E402

MP4 = b"\x00\x00\x00\x18ftypisom" + b"0" * 32


def _upload(client, headers, shot_id, data):
    return client.post(f"/api/v1/films/shots/{shot_id}/clip", headers=headers, content=data)


def _probe(monkeypatch, seconds):
    monkeypatch.setattr("app.services.film_service.probe_duration_seconds", lambda path: seconds)


def test_today_quota_is_stable_for_the_day(client, owner_headers, business, monkeypatch):
    from app.services.film_service import FilmService, wib_today

    assert wib_today(datetime(2026, 12, 12, 18, 0, tzinfo=timezone.utc)) == date(2026, 12, 13)
    assert wib_today(datetime(2026, 12, 12, 16, 0, tzinfo=timezone.utc)) == date(2026, 12, 12)
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch)
    _probe(monkeypatch, 8.0)
    bid = uuid.UUID(business["id"])
    day = date(2030, 1, 1)
    db = SessionLocal()
    try:
        service = FilmService(db)
        first = service.today_quota(bid, day)
        assert [s.number for s in first] == [1, 2, 3, 4, 5]
        assert [s.id for s in service.today_quota(bid, day)] == [s.id for s in first]
        first_ids = [str(s.id) for s in first]
    finally:
        db.close()
    assert _upload(client, owner_headers, first_ids[0], MP4).status_code == 200
    db = SessionLocal()
    try:
        service = FilmService(db)
        assert [str(s.id) for s in service.today_quota(bid, day)] == first_ids
        assert [s.number for s in service.today_quota(bid, date(2030, 1, 2))] == [2, 3, 4, 5, 6]
    finally:
        db.close()
    today = client.get(f"/api/v1/films/today?business_id={business['id']}", headers=owner_headers)
    assert today.status_code == 200, today.text
    assert len(today.json()["shots"]) == 5


def test_pack_shows_prompts_only_for_approved_shots(client, owner_headers, business, monkeypatch):
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch)
    shots = _episode(client, owner_headers, episode["id"])["shots"]
    edit = client.patch(
        f"/api/v1/films/shots/{shots[4]['id']}", headers=owner_headers, json={"narration": "Narasi baru yang singkat."}
    )
    assert edit.status_code == 200 and edit.json()["approval"] == "needs_approval"
    pack = client.get(f"/api/v1/films/episodes/{episode['id']}/pack", headers=owner_headers)
    assert pack.status_code == 200, pack.text
    body = pack.json()
    assert body["progress"] == {"done": 0, "total": 38}
    by_number = {s["number"]: s for s in body["shots"]}
    assert by_number[5]["flow_prompt"] is None and by_number[6]["flow_prompt"]
    assert by_number[1]["mode"] == "Frames to Video" and by_number[1]["frame_pending"] is True
    assert by_number[1]["start"] == "0:00" and by_number[11]["start"] == "1:20" and by_number[11]["end"] == "1:28"
    assert [c["key"] for c in body["characters"]][:2] == ["UMAR", "KAKEK"]
    assert body["characters"][0]["sheet_url"] is None
    assert by_number[5]["id"] not in body["today"] and by_number[1]["id"] in body["today"]


def test_clip_upload_rejects_wrong_files_and_replaces(client, owner_headers, business, monkeypatch):
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch)
    shot_id = _episode(client, owner_headers, episode["id"])["shots"][0]["id"]
    _probe(monkeypatch, 8.0)
    assert _upload(client, owner_headers, shot_id, PNG).status_code == 422
    assert _upload(client, owner_headers, shot_id, b"<html>hello world</html>").status_code == 422
    assert _upload(client, owner_headers, shot_id, MP4 + b"0" * (81 * 1024 * 1024)).status_code == 422
    _probe(monkeypatch, 30.0)
    assert _upload(client, owner_headers, shot_id, MP4).status_code == 422
    db = SessionLocal()
    try:
        assert db.get(FilmShot, uuid.UUID(shot_id)).clip_asset_id is None
        project_id = db.get(FilmEpisode, uuid.UUID(episode["id"])).project_id
        assert not db.scalars(
            select(ContentAsset).where(ContentAsset.project_id == project_id, ContentAsset.asset_type == "clip")
        ).all()
    finally:
        db.close()
    _probe(monkeypatch, 8.0)
    ok = _upload(client, owner_headers, shot_id, MP4)
    assert ok.status_code == 200, ok.text
    first = ok.json()["clip_url"]
    assert first
    second = _upload(client, owner_headers, shot_id, MP4 + b"1")
    assert second.status_code == 200 and second.json()["clip_url"] != first


def test_last_clip_completes_the_episode(client, owner_headers, business, monkeypatch):
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch)
    shots = _episode(client, owner_headers, episode["id"])["shots"]
    _probe(monkeypatch, 8.0)
    db = SessionLocal()
    try:
        project_id = db.get(FilmEpisode, uuid.UUID(episode["id"])).project_id
        for s in shots[1:-1]:
            asset = ContentAsset(
                project_id=project_id, business_id=uuid.UUID(business["id"]), asset_type="clip",
                name="c", storage_url="/c.mp4", mime_type="video/mp4", meta={},
            )
            db.add(asset)
            db.flush()
            db.get(FilmShot, uuid.UUID(s["id"])).clip_asset_id = asset.id
        db.commit()
    finally:
        db.close()
    assert _upload(client, owner_headers, shots[0]["id"], MP4).status_code == 200
    assert _episode(client, owner_headers, episode["id"])["status"] == "approved"
    assert _upload(client, owner_headers, shots[-1]["id"], MP4).status_code == 200
    assert _episode(client, owner_headers, episode["id"])["status"] == "clips_complete"


# ------------------------------------------------------------- Task 7 fix round 1


def test_empty_quota_is_not_stored_and_picks_up_later(client, owner_headers, business, monkeypatch):
    from app.models.film import FilmQuota

    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    today = f"/api/v1/films/today?business_id={business['id']}"
    assert client.get(today, headers=owner_headers).json() == {"shots": []}
    db = SessionLocal()
    try:
        assert not db.scalars(select(FilmQuota).where(FilmQuota.business_id == uuid.UUID(business["id"]))).all()
    finally:
        db.close()
    queue.extend(_clean_run())
    assert _approve(client, owner_headers, episode["id"]).status_code == 200
    assert len(client.get(today, headers=owner_headers).json()["shots"]) == 5


def test_quota_race_loser_uses_the_stored_row(client, owner_headers, business, monkeypatch):
    from app.models.film import FilmQuota
    from app.services.film_service import FilmService, wib_today

    series, episode = _approved_episode(client, owner_headers, business, monkeypatch)
    bid = uuid.UUID(business["id"])
    day = wib_today()
    db = SessionLocal()
    try:
        winner_shot = db.scalar(
            select(FilmShot).where(FilmShot.episode_id == uuid.UUID(episode["id"]), FilmShot.number == 7)
        )
        winner_id = winner_shot.id
        service = FilmService(db)
        real = db.scalar
        state = {"first": True}

        def racing(stmt, *a, **k):
            result = real(stmt, *a, **k)
            if state["first"]:  # the winner commits between our read and our insert
                state["first"] = False
                other = SessionLocal()
                try:
                    other.add(FilmQuota(business_id=bid, day=day, shot_ids=[str(winner_id)]))
                    other.commit()
                finally:
                    other.close()
            return result

        monkeypatch.setattr(db, "scalar", racing)
        assert [s.id for s in service.today_quota(bid, day)] == [winner_id]
    finally:
        db.close()


def test_clip_upload_refuses_huge_content_length(client, owner_headers, business, monkeypatch):
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch)
    shot_id = _episode(client, owner_headers, episode["id"])["shots"][0]["id"]
    r = client.post(
        f"/api/v1/films/shots/{shot_id}/clip",
        headers={**owner_headers, "Content-Length": str(90 * 1024 * 1024)},
        content=MP4,
    )
    assert r.status_code == 422


# ------------------------------------------------------------- without laptop pictures (the default)


def test_laptop_pictures_are_off_by_default():
    from app.core.config import Settings

    assert Settings().film_laptop_pictures is False


def test_without_laptop_pictures_nothing_is_queued_and_flow_modes_follow_the_cast(
    client, owner_headers, business, monkeypatch
):
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch, pictures=False)
    db = SessionLocal()
    try:
        jobs = db.scalars(select(LocalRenderJob).where(LocalRenderJob.style == "film3d")).all()
        assert jobs == []
    finally:
        db.close()
    body = client.get(f"/api/v1/films/episodes/{episode['id']}/pack", headers=owner_headers).json()
    assert body["pictures"] is False
    shots = body["shots"]
    assert all(s["frame_pending"] is False and s["frame_failed"] is False for s in shots)
    detail = {s["id"]: s for s in _episode(client, owner_headers, episode["id"])["shots"]}
    for s in shots:
        frame_cast = {"UMAR", "KAKEK"} & set(detail[s["id"]]["characters"])
        assert s["mode"] == ("Ingredients to Video" if frame_cast else "Text to Video"), s["number"]
    assert {s["mode"] for s in shots} == {"Ingredients to Video", "Text to Video"}
    # a shot in the same place as the one before continues that clip; its prompt and the detail agree
    assert shots[0]["continues_from"] is None
    for prev, s in zip(shots, shots[1:]):
        same = detail[prev["id"]]["location"].strip().lower() == detail[s["id"]]["location"].strip().lower()
        assert s["continues_from"] == (prev["number"] if same else None)
        assert ("CONTINUITY:" in s["flow_prompt"]) == same
        assert s["flow_prompt"] == detail[s["id"]]["flow_prompt"]
    # asking the laptop to draw is refused while the pictures are off
    queued = client.post(f"/api/v1/films/episodes/{episode['id']}/pictures", headers=owner_headers)
    assert queued.status_code == 422 and "dimatikan" in queued.text
    redraw = client.post(f"/api/v1/films/shots/{shots[0]['id']}/redraw", headers=owner_headers)
    assert redraw.status_code == 422 and "dimatikan" in redraw.text
    # editing the start picture text queues no redraw
    edit = client.patch(
        f"/api/v1/films/shots/{shots[10]['id']}", headers=owner_headers, json={"start_frame": "A quiet desert road at dusk"}
    )
    assert edit.status_code == 200, edit.text
    db = SessionLocal()
    try:
        assert db.scalars(select(LocalRenderJob).where(LocalRenderJob.style == "film3d")).all() == []
    finally:
        db.close()


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def test_next_shot_in_the_same_place_offers_the_last_picture_of_the_clip(client, owner_headers, business, monkeypatch):
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch, pictures=False)
    url = f"/api/v1/films/episodes/{episode['id']}/pack"
    shots = client.get(url, headers=owner_headers).json()["shots"]
    prev, nxt = next((p, s) for p, s in zip(shots, shots[1:]) if s["continues_from"] == p["number"])
    assert nxt["previous_last_frame_url"] is None  # no clip yet
    _probe(monkeypatch, 8.0)
    monkeypatch.setattr("app.services.film_service.last_frame_png", lambda path: PNG)
    assert _upload(client, owner_headers, prev["id"], MP4).status_code == 200
    by_id = {s["id"]: s for s in client.get(url, headers=owner_headers).json()["shots"]}
    frame = by_id[nxt["id"]]["previous_last_frame_url"]
    assert frame and frame.endswith(".png")
    new_place = [s for s in by_id.values() if s["continues_from"] is None]
    assert new_place and all(s["previous_last_frame_url"] is None for s in new_place)


def test_last_frame_is_skipped_without_ffmpeg(client, owner_headers, business, monkeypatch):
    from pathlib import Path

    from app.services import film_service

    monkeypatch.setattr(film_service.shutil, "which", lambda name: None)
    assert film_service.last_frame_png(Path("missing.mp4")) is None


def test_owner_uploads_a_character_picture_made_in_flow(client, owner_headers, business, monkeypatch):
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch, pictures=False)
    pack = client.get(f"/api/v1/films/episodes/{episode['id']}/pack", headers=owner_headers).json()
    umar = next(c for c in pack["characters"] if c["key"] == "UMAR")
    assert umar["kind"] == "frame" and umar["sheet_url"] is None and "faceless" in umar["sheet_prompt"].lower()

    bad = client.post(f"/api/v1/films/characters/{umar['id']}/sheet", headers=owner_headers, content=b"not an image")
    assert bad.status_code == 422
    ok = client.post(f"/api/v1/films/characters/{umar['id']}/sheet", headers=owner_headers, content=PNG)
    assert ok.status_code == 200 and ok.json()["sheet_url"]

    pack = client.get(f"/api/v1/films/episodes/{episode['id']}/pack", headers=owner_headers).json()
    assert next(c for c in pack["characters"] if c["key"] == "UMAR")["sheet_url"] == ok.json()["sheet_url"]
    with_umar = [s for s in pack["shots"] if s["mode"] == "Ingredients to Video"]
    assert with_umar and all(ok.json()["sheet_url"] in s["sheet_urls"] for s in with_umar if s["sheet_urls"])
