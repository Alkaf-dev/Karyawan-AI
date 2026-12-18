"""Fixes from the whole-branch review of Film Sirah stage 1."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

import test_film_plan
from app.core.database import SessionLocal
from app.models.base import utcnow
from app.models.film import FilmEpisode, FilmSeries, FilmShot
from app.models.local_render import LocalRenderJob
from app.models.user import AuditLog
from app.services.film_rules import has_missing_reference, validate_shots
from app.services.film_script import FilmScriptWriter
from test_film_flow import _approve, _approved_episode, _clean_film_jobs, _drafted, _set_shot  # noqa: F401
from test_film_rules import _chars, _dict, _msgs, _shot, _validate
from test_film_script import _clean_run, _episode, queue


# ---------------------------------------------------------------- rules


def test_ambience_and_tone_are_scanned_for_banned_names():
    assert "tidak boleh tampil di layar (ambience)" in _msgs(_validate([_shot(ambience="Nabi Ibrahim praying")]))
    tone = {"speaker": "GURU", "tone": "like Ali speaking", "line": "Mereka berangkat"}
    assert "(nada dialog)" in _msgs(_validate([_shot(dialogue=tone)]))


def test_more_names_are_banned_but_look_alikes_pass():
    for name in ("Ali", "Abdullah", "Luth", "Lut", "Saudah", "Ummu Habibah", "Juwairiyah", "Shafiyyah", "Safiyyah",
                 "Maimunah", "Mariyah", "Maria al-Qibtiyya", "Ruqayyah", "Ummu Kultsum", "Ummu Kulthum",
                 "Ya'qub", "Ya’qub", "Ali's", "Abdullahnya"):
        problems = _validate([_shot(start_frame=f"{name} waits")])
        assert len(problems) == 1 and "tidak boleh tampil" in problems[0], name
    ok = _shot(start_frame="Bilal and Khalid walk past a lutung, a salim trader and Alina")
    assert _validate([ok]) == []


def test_missing_reference_is_found_in_every_text_field():
    assert has_missing_reference([_shot(actions=[{"from": 0, "to": 8, "text": "x [PERLU RUJUKAN]"}])])
    for field in ("start_frame", "camera", "location", "ambience"):
        assert has_missing_reference([_shot(**{field: "a [PERLU RUJUKAN] b"})]), field
    tone = {"speaker": "GURU", "tone": "[PERLU RUJUKAN]", "line": "halo"}
    assert has_missing_reference([_shot(dialogue=tone)])
    assert has_missing_reference([_dict(_shot())], ["Judul [PERLU RUJUKAN]"])
    assert not has_missing_reference([_shot()], ["Judul", "Pelajaran"])


def test_marker_in_actions_blocks_approval(client, owner_headers, business, monkeypatch):
    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    _set_shot(episode["id"], 5, actions=[{"from": 0, "to": 8, "text": "They ride [PERLU RUJUKAN]"}])
    response = _approve(client, owner_headers, episode["id"])
    assert response.status_code == 422 and "5" in response.text
    assert _episode(client, owner_headers, episode["id"])["status"] == "needs_approval"


# ---------------------------------------------------------------- series patch


def test_series_patch_extends_the_ban(client, owner_headers, business, monkeypatch, other_user):
    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    url = f"/api/v1/films/series/{series['id']}"
    shot = _episode(client, owner_headers, episode["id"])["shots"][4]
    edit = {"start_frame": "Zaid waits by the well"}
    assert client.patch(f"/api/v1/films/shots/{shot['id']}", headers=owner_headers, json=edit).status_code == 200

    response = client.patch(
        url, headers=owner_headers,
        json={"extra_forbidden": ["  Zaid ", "", "Zaid", "Bilal ibn"], "rules_note": " catatan ", "style": " 3D soft "},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["extra_forbidden"] == ["Zaid", "Bilal ibn"] and body["rules_note"] == "catatan"
    assert body["style"] == "3D soft"
    assert client.patch(f"/api/v1/films/shots/{shot['id']}", headers=owner_headers, json=edit).status_code == 422

    assert client.patch(url, headers=owner_headers, json={"style": None}).status_code == 422
    assert client.patch(url, headers=owner_headers, json={"plan_status": "approved"}).status_code == 422
    assert client.patch(url, headers=other_user["headers"], json={"rules_note": "x"}).status_code in (403, 404)


# ---------------------------------------------------------------- state


def _set_clip(shot_id, episode_id, business_id):
    from app.models.content import ContentAsset

    db = SessionLocal()
    try:
        episode = db.get(FilmEpisode, uuid.UUID(episode_id))
        asset = ContentAsset(
            project_id=episode.project_id, business_id=uuid.UUID(business_id), asset_type="clip",
            name="c", storage_url="/c.mp4", mime_type="video/mp4", meta={},
        )
        db.add(asset)
        db.flush()
        db.get(FilmShot, uuid.UUID(shot_id)).clip_asset_id = asset.id
        episode.status = "clips_complete"
        db.commit()
    finally:
        db.close()


def test_content_edit_drops_the_clip_and_reopens_the_episode(client, owner_headers, business, monkeypatch):
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch)
    shots = _episode(client, owner_headers, episode["id"])["shots"]
    _set_clip(shots[4]["id"], episode["id"], business["id"])
    _set_clip(shots[5]["id"], episode["id"], business["id"])
    free = client.patch(f"/api/v1/films/shots/{shots[5]['id']}", headers=owner_headers, json={"camera": "pan"})
    assert free.status_code == 200
    db = SessionLocal()
    try:
        assert db.get(FilmShot, uuid.UUID(shots[5]["id"])).clip_asset_id is not None
    finally:
        db.close()
    edit = client.patch(
        f"/api/v1/films/shots/{shots[4]['id']}", headers=owner_headers, json={"narration": "Narasi baru."}
    )
    assert edit.status_code == 200, edit.text
    assert edit.json()["clip_asset_id"] is None and edit.json()["approval"] == "needs_approval"
    assert _episode(client, owner_headers, episode["id"])["status"] == "approved"


def test_approving_a_shot_is_audited(client, owner_headers, business, monkeypatch):
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch)
    shot = _episode(client, owner_headers, episode["id"])["shots"][4]
    client.patch(f"/api/v1/films/shots/{shot['id']}", headers=owner_headers, json={"narration": "Narasi baru."})
    assert client.post(f"/api/v1/films/shots/{shot['id']}/approve", headers=owner_headers).status_code == 200
    db = SessionLocal()
    try:
        row = db.scalar(select(AuditLog).where(AuditLog.entity_id == shot["id"]))
        assert row and row.action == "film.shot_approved"
    finally:
        db.close()


def _age(model, row_id, minutes):
    db = SessionLocal()
    try:
        row = db.get(model, uuid.UUID(row_id))
        if model is FilmSeries:
            row.plan_status = "drafting"
        else:
            row.status = "drafting"
        row.draft_started_at = None if minutes is None else utcnow() - timedelta(minutes=minutes)
        db.commit()
    finally:
        db.close()


def test_fresh_drafting_episode_is_refused_a_stale_one_is_not(client, owner_headers, business, monkeypatch):
    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    url = f"/api/v1/films/episodes/{episode['id']}/regenerate"
    _age(FilmEpisode, episode["id"], 1)
    refused = client.post(url, headers=owner_headers)
    assert refused.status_code == 409, refused.text
    queue.extend(_clean_run())
    _age(FilmEpisode, episode["id"], 16)
    assert client.post(url, headers=owner_headers).status_code == 200
    queue.extend(_clean_run())
    _age(FilmEpisode, episode["id"], None)
    assert client.post(url, headers=owner_headers).status_code == 200


def test_fresh_drafting_plan_is_refused_a_stale_one_is_not(client, owner_headers, business, monkeypatch):
    test_film_plan._fake(monkeypatch, [test_film_plan._items(45)])
    test_film_plan._budget(uuid.UUID(business["id"]))
    series = test_film_plan._series(client, owner_headers, business)
    _age(FilmSeries, series["id"], 2)
    assert test_film_plan._generate(client, owner_headers, series["id"]).status_code == 409
    _age(FilmSeries, series["id"], 20)
    response = test_film_plan._generate(client, owner_headers, series["id"])
    assert response.status_code == 200 and response.json()["plan_status"] == "needs_approval"
    assert response.json()["draft_started_at"]


def test_listing_exposes_episode_draft_start(client, owner_headers, business, monkeypatch):
    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    listing = client.get(f"/api/v1/films/series?business_id={business['id']}", headers=owner_headers).json()
    assert listing[0]["episodes"][0]["draft_started_at"]


def test_duplicate_shot_numbers_and_plan_items_are_refused(client, owner_headers, business, monkeypatch):
    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    db = SessionLocal()
    try:
        db.add(FilmShot(episode_id=uuid.UUID(episode["id"]), number=1))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        row = db.get(FilmEpisode, uuid.UUID(episode["id"]))
        db.add(FilmEpisode(
            series_id=row.series_id, business_id=row.business_id, project_id=row.project_id,
            plan_item_id=row.plan_item_id, number=99,
        ))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()


def test_regenerating_an_episode_rewrites_its_shots(client, owner_headers, business, monkeypatch):
    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    queue.extend(_clean_run())
    assert client.post(f"/api/v1/films/episodes/{episode['id']}/regenerate", headers=owner_headers).status_code == 200
    body = _episode(client, owner_headers, episode["id"])
    assert body["status"] == "needs_approval" and [s["number"] for s in body["shots"]] == list(range(1, 39))


# ---------------------------------------------------------------- outline


def _writer():
    return FilmScriptWriter(None)


def _parts(*sizes):
    out = [{"title": "Pembuka", "shots": 2, "summary": "a", "source_ref": "s"}]
    out += [{"title": f"Isi {i}", "shots": n, "summary": f"ringkas {i}", "source_ref": "s"} for i, n in enumerate(sizes)]
    out.append({"title": "Penutup", "shots": 2, "summary": "z", "source_ref": "s"})
    return out


def test_a_34_shot_part_is_split_into_chunks_that_keep_the_summary():
    data = {"title": "t", "lesson": "l", "characters": [], "parts": _parts(34)}
    result = _writer()._parse_outline(data, 38)
    middle = result["parts"][1:-1]
    assert len(middle) >= 3 and all(p["shots"] <= 12 for p in middle)
    assert sum(p["shots"] for p in middle) == 34
    assert all(p["summary"] == "ringkas 0" and p["frame"] is False for p in middle)
    assert result["parts"][0]["frame"] and result["parts"][-1]["frame"]


def test_companion_without_description_is_repairable():
    from app.services.film_script import _Invalid

    data = {"title": "t", "lesson": "l", "parts": _parts(34),
            "characters": [{"key": "ABU_BAKR", "name": "Abu Bakar", "description": "  "}]}
    with pytest.raises(_Invalid) as err:
        _writer()._parse_outline(data, 38)
    assert "ABU_BAKR" in err.value.args[0][0]


# ---------------------------------------------------------------- plan approval carries on


def test_approving_the_plan_again_writes_the_next_episode(client, owner_headers, business, monkeypatch):
    series, episode = _drafted(client, owner_headers, business, monkeypatch)
    db = SessionLocal()
    try:
        db.get(FilmSeries, uuid.UUID(series["id"])).plan_status = "needs_approval"
        db.commit()
    finally:
        db.close()
    queue.extend(_clean_run())
    assert _approve(client, owner_headers, episode["id"]).status_code == 200
    db = SessionLocal()
    try:
        assert len(db.scalars(select(FilmEpisode).where(FilmEpisode.series_id == uuid.UUID(series["id"]))).all()) == 1
    finally:
        db.close()
    queue.extend(_clean_run())
    done = client.post(f"/api/v1/films/series/{series['id']}/plan/approve", headers=owner_headers)
    assert done.status_code == 200, done.text
    assert [e["number"] for e in done.json()["episodes"]] == [1, 2]


# ---------------------------------------------------------------- pack


def test_pack_shows_a_failed_picture(client, owner_headers, business, monkeypatch):
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch)
    db = SessionLocal()
    try:
        job = db.scalar(
            select(LocalRenderJob).where(
                LocalRenderJob.project_id == db.get(FilmEpisode, uuid.UUID(episode["id"])).project_id,
                LocalRenderJob.scene_key.like("film-shot:%"),
            )
        )
        failed_key = job.scene_key
        job.status = "failed"
        db.commit()
    finally:
        db.close()
    pack = client.get(f"/api/v1/films/episodes/{episode['id']}/pack", headers=owner_headers).json()
    flags = {f"film-shot:{s['id']}": s for s in pack["shots"]}
    assert flags[failed_key]["frame_failed"] is True and flags[failed_key]["frame_pending"] is False
    others = [s for k, s in flags.items() if k != failed_key]
    assert all(s["frame_failed"] is False for s in others) and others[0]["frame_pending"] is True
    assert all(c["id"] for c in pack["characters"])
