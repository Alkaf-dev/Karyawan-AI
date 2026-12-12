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
from app.models.film import FilmEpisode, FilmPlanItem, FilmShot  # noqa: E402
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
