from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.errors import ProviderBusyError
from app.models.base import utcnow
from app.models.film import FilmCharacter, FilmEpisode, FilmPlanItem, FilmSeries, FilmShot
from app.services.content_factory import ContentFactory

SOURCE = "Al-Qur'an; Qashashul Anbiya (Ibnu Katsir)"
prompts: list[str] = []
queue: list = []


def _fake(monkeypatch, replies):
    """Fake the free model. `replies` are consumed in order; an Exception instance is raised instead."""
    prompts.clear()
    queue.clear()
    queue.extend(replies)
    monkeypatch.setattr(settings, "visual_planning_provider", "gemini")
    monkeypatch.setattr(settings, "visual_planning_model", "free-model")
    monkeypatch.setattr(settings, "visual_planning_fallback_models", "")
    monkeypatch.setattr(settings, "celery_task_always_eager", True)
    monkeypatch.setattr(settings, "film_auto_review", False)  # tests that need it switch it back on
    monkeypatch.setattr("app.services.ai.provider_is_configured", lambda *a, **k: True)

    def fake_llm(self, **kwargs):
        prompts.append(kwargs["prompt"])
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply

        class Result:
            @staticmethod
            def try_json():
                return reply

        return Result(), None

    monkeypatch.setattr(ContentFactory, "_run_llm", fake_llm)


def _shot(number: int, frame: bool, **over) -> dict:
    shot = {
        "number": number,
        "location": "Sebuah rumah sederhana" if frame else "Lembah berbatu yang tenang",
        "characters": ["UMAR", "KAKEK"] if frame else ["ABU_BAKR"],
        "start_frame": "Wide shot of the scene",
        "camera": "slow push-in",
        "actions": [{"from": 0, "to": 4, "text": "A quiet moment."}, {"from": 4, "to": 8, "text": "It continues."}],
        "dialogue": {"speaker": "KAKEK" if frame else "ABU_BAKR", "tone": "calm", "line": "Dengarkan baik-baik."},
        "narration": "",
        "ambience": "soft wind",
        "source_ref": SOURCE,
    }
    shot.update(over)
    return shot


def _part(first: int, count: int, frame: bool) -> dict:
    return {"shots": [_shot(first + i, frame) for i in range(count)]}


def _story() -> list:
    return [_part(3, 12, False), _part(15, 6, False), _part(21, 12, False), _part(33, 4, False)]


def _outline(parts=None, title="Judul Naskah", lesson="Tawakal kepada Allah") -> dict:
    parts = parts or [
        {"title": "Pembuka", "shots": 2, "summary": "Umar bertanya.", "source_ref": SOURCE},
        {"title": "Perjalanan", "shots": 12, "summary": "Cerita.", "source_ref": SOURCE},
        {"title": "Persiapan", "shots": 6, "summary": "Cerita.", "source_ref": SOURCE},
        {"title": "Ujian", "shots": 12, "summary": "Cerita.", "source_ref": SOURCE},
        {"title": "Akhir", "shots": 4, "summary": "Cerita.", "source_ref": SOURCE},
        {"title": "Penutup", "shots": 2, "summary": "Pelajaran.", "source_ref": SOURCE},
    ]
    return {
        "title": title,
        "lesson": lesson,
        "characters": [{"key": "ABU_BAKR", "name": "Abu Bakar", "description": "man in a brown robe"}],
        "parts": parts,
    }


def _clean_run() -> list:
    return [_outline(), _part(1, 2, True), *_story(), _part(37, 2, True)]


def _budget(business_id):
    from app.models.business import BusinessBudget
    from app.services.budget import BudgetService

    db = SessionLocal()
    try:
        if not db.scalar(select(BusinessBudget).where(BusinessBudget.business_id == business_id)):
            db.add(
                BusinessBudget(
                    business_id=business_id,
                    month=BudgetService.current_month(),
                    total_amount=Decimal("5"),
                    ai_budget=Decimal("4"),
                )
            )
            db.commit()
    finally:
        db.close()


def _approved_series(client, owner_headers, business, n=3) -> dict:
    _budget(uuid.UUID(business["id"]))
    series = client.post(
        "/api/v1/films/series", headers=owner_headers, json={"business_id": business["id"], "title": "Sirah"}
    ).json()
    db = SessionLocal()
    try:
        for i in range(1, n + 1):
            db.add(
                FilmPlanItem(
                    series_id=uuid.UUID(series["id"]),
                    position=i,
                    title=f"Episode {i}",
                    era="Era",
                    summary=f"Ringkasan {i}.",
                    key_events=["a", "b"],
                    source_book=SOURCE,
                )
            )
        row = db.get(FilmSeries, uuid.UUID(series["id"]))
        row.plan_status = "approved"
        db.commit()
    finally:
        db.close()
    return series


def _next(client, owner_headers, series_id):
    return client.post(f"/api/v1/films/series/{series_id}/next-episode", headers=owner_headers)


def _episode(client, owner_headers, episode_id) -> dict:
    response = client.get(f"/api/v1/films/episodes/{episode_id}", headers=owner_headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_episode_script_has_38_shots_of_8_seconds(client, owner_headers, business, monkeypatch):
    _fake(monkeypatch, _clean_run())
    series = _approved_series(client, owner_headers, business)
    response = _next(client, owner_headers, series["id"])
    assert response.status_code in (200, 201), response.text
    episode = _episode(client, owner_headers, response.json()["id"])
    assert episode["status"] == "needs_approval" and episode["error"] == ""
    assert episode["title"] == "Judul Naskah" and episode["lesson"] == "Tawakal kepada Allah"
    shots = episode["shots"]
    assert len(shots) == 38
    assert [s["number"] for s in shots] == list(range(1, 39))
    assert shots[37]["start_seconds"] == 296
    assert all(s["approval"] == "needs_approval" for s in shots)
    for s in shots[:2] + shots[36:]:
        assert set(s["characters"]) <= {"UMAR", "KAKEK"}
    assert all("ABU_BAKR" in s["characters"] for s in shots[2:36])
    db = SessionLocal()
    try:
        companion = db.scalar(
            select(FilmCharacter).where(
                FilmCharacter.series_id == uuid.UUID(series["id"]), FilmCharacter.key == "ABU_BAKR"
            )
        )
        assert companion and companion.kind == "companion"
    finally:
        db.close()
    assert len(prompts) == 7
    for p in prompts:
        assert SOURCE in p and "[PERLU RUJUKAN]" in p


def test_outline_without_frame_parts_is_reasked(client, owner_headers, business, monkeypatch):
    bad = _outline(
        parts=[
            {"title": "Pembuka", "shots": 2, "summary": "x", "source_ref": SOURCE},
            {"title": "Isi", "shots": 36, "summary": "x", "source_ref": SOURCE},
        ]
    )
    _fake(monkeypatch, [bad, *_clean_run()])
    series = _approved_series(client, owner_headers, business)
    response = _next(client, owner_headers, series["id"])
    episode = _episode(client, owner_headers, response.json()["id"])
    assert episode["status"] == "needs_approval" and len(episode["shots"]) == 38
    assert "Penutup" in prompts[1] and "Pembuka" in prompts[1]


def test_episode_two_prompt_recalls_episode_one(client, owner_headers, business, monkeypatch):
    _fake(monkeypatch, _clean_run())
    series = _approved_series(client, owner_headers, business)
    first = _next(client, owner_headers, series["id"]).json()
    db = SessionLocal()
    try:
        ep = db.get(FilmEpisode, uuid.UUID(first["id"]))
        ep.status = "approved"
        db.commit()
    finally:
        db.close()
    _fake(monkeypatch, _clean_run())
    second = _next(client, owner_headers, series["id"])
    assert second.status_code in (200, 201), second.text
    assert second.json()["number"] == 2
    assert "Judul Naskah" in prompts[0] and "Tawakal kepada Allah" in prompts[0]


def test_bad_shots_are_repaired_then_fail_cleanly(client, owner_headers, business, monkeypatch):
    bad = _part(1, 2, True)
    bad["shots"][0]["characters"] = ["ABU_BAKR"]  # a story character in a frame scene
    _fake(monkeypatch, [_outline(), bad, bad, bad])
    series = _approved_series(client, owner_headers, business)
    response = _next(client, owner_headers, series["id"])
    episode = _episode(client, owner_headers, response.json()["id"])
    assert episode["status"] == "draft_failed" and "tidak lolos" in episode["error"]
    assert episode["shots"] == []
    assert len(prompts) == 4  # outline + 1 ask + 2 re-asks
    assert "adegan 1" in prompts[2]

    # variant: the second attempt is clean
    series2 = _approved_series(client, owner_headers, business)
    good = [_part(1, 2, True), *_story(), _part(37, 2, True)]
    _fake(monkeypatch, [_outline(), bad, *good])
    response = _next(client, owner_headers, series2["id"])
    episode = _episode(client, owner_headers, response.json()["id"])
    assert episode["status"] == "needs_approval" and len(episode["shots"]) == 38
    assert len(prompts) == 8  # exactly 2 calls for the first part


def test_busy_model_marks_draft_failed_and_retry_starts_over(client, owner_headers, business, monkeypatch):
    busy = ProviderBusyError("Model sibuk until 14:00")
    _fake(monkeypatch, [_outline(), _part(1, 2, True), busy])
    series = _approved_series(client, owner_headers, business)
    response = _next(client, owner_headers, series["id"])
    episode_id = response.json()["id"]
    episode = _episode(client, owner_headers, episode_id)
    assert episode["status"] == "draft_failed" and "14:00" in episode["error"]
    assert episode["shots"] == []

    queue.extend(_clean_run())
    again = client.post(f"/api/v1/films/episodes/{episode_id}/regenerate", headers=owner_headers)
    assert again.status_code in (200, 202), again.text
    episode = _episode(client, owner_headers, episode_id)
    assert episode["status"] == "needs_approval" and len(episode["shots"]) == 38


def test_no_free_planner_configured_is_refused(client, owner_headers, business, monkeypatch):
    _fake(monkeypatch, _clean_run())
    monkeypatch.setattr(settings, "visual_planning_provider", "")
    series = _approved_series(client, owner_headers, business)
    response = _next(client, owner_headers, series["id"])
    episode = _episode(client, owner_headers, response.json()["id"])
    assert episode["status"] == "draft_failed" and "Model gratis" in episode["error"]
    assert prompts == []


def test_unapproved_shots_have_no_flow_prompt(client, owner_headers, business, monkeypatch):
    _fake(monkeypatch, _clean_run())
    series = _approved_series(client, owner_headers, business)
    response = _next(client, owner_headers, series["id"])
    episode = _episode(client, owner_headers, response.json()["id"])
    assert len(episode["shots"]) == 38
    assert all(s["flow_prompt"] is None for s in episode["shots"])

    db = SessionLocal()
    try:
        shot = db.scalar(
            select(FilmShot).where(FilmShot.episode_id == uuid.UUID(episode["id"]), FilmShot.number == 1)
        )
        shot.approval = "approved"
        db.commit()
    finally:
        db.close()
    shots = _episode(client, owner_headers, episode["id"])["shots"]
    assert "No music." in shots[0]["flow_prompt"] and shots[1]["flow_prompt"] is None


def test_banned_companion_in_outline_is_reasked(client, owner_headers, business, monkeypatch):
    bad = _outline()
    bad["characters"] = [{"key": "NABI_IBRAHIM", "name": "Ibrahim", "description": "man"}]
    _fake(monkeypatch, [bad, *_clean_run()])
    series = _approved_series(client, owner_headers, business)
    response = _next(client, owner_headers, series["id"])
    episode = _episode(client, owner_headers, response.json()["id"])
    assert episode["status"] == "needs_approval"
    assert "NABI_IBRAHIM" in prompts[1] and "tidak boleh tampil" in prompts[1]


def test_malformed_outline_is_reasked_not_crashed(client, owner_headers, business, monkeypatch):
    bad = _outline()
    bad["characters"] = "ABU_BAKR"
    _fake(monkeypatch, [bad, *_clean_run()])
    series = _approved_series(client, owner_headers, business)
    episode = _episode(client, owner_headers, _next(client, owner_headers, series["id"]).json()["id"])
    assert episode["status"] == "needs_approval"


def test_stuck_drafting_episode_can_be_regenerated(client, owner_headers, business, monkeypatch):
    _fake(monkeypatch, [ProviderBusyError("x until 14:00")])
    series = _approved_series(client, owner_headers, business)
    first = _next(client, owner_headers, series["id"]).json()
    db = SessionLocal()
    try:
        stuck = db.get(FilmEpisode, uuid.UUID(first["id"]))
        stuck.status = "drafting"
        stuck.draft_started_at = utcnow() - timedelta(minutes=16)
        db.commit()
    finally:
        db.close()
    queue.extend(_clean_run())
    again = client.post(f"/api/v1/films/episodes/{first['id']}/regenerate", headers=owner_headers)
    assert again.status_code in (200, 202), again.text
    assert _episode(client, owner_headers, first["id"])["status"] == "needs_approval"


def test_next_episode_is_refused_while_one_is_drafting(client, owner_headers, business, monkeypatch):
    _fake(monkeypatch, [_outline(), _part(1, 2, True), ProviderBusyError("x until 14:00")])
    series = _approved_series(client, owner_headers, business)
    first = _next(client, owner_headers, series["id"])
    assert first.status_code in (200, 201)
    db = SessionLocal()
    try:
        ep = db.get(FilmEpisode, uuid.UUID(first.json()["id"]))
        ep.status = "drafting"
        db.commit()
    finally:
        db.close()
    assert _next(client, owner_headers, series["id"]).status_code == 422
