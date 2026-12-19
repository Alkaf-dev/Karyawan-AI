from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.film import FilmEpisode, FilmShot
from app.models.film import FilmEpisode as _Ep
from app.services.film_review import duplicate_problems, parse_review, review_prompt
from tests.test_film_script import _approved_series, _clean_run, _fake, _next, _shot, prompts

PASS = {"problems": []}


@pytest.fixture
def notices(monkeypatch):
    sent: list[str] = []
    monkeypatch.setattr("app.services.film_reminders.notify_owner", lambda db, bid, text, title="": sent.append(text))
    return sent


def _auto(monkeypatch, replies):
    _fake(monkeypatch, replies)
    monkeypatch.setattr(settings, "film_auto_review", True)


def _episodes(series_id: str) -> list[FilmEpisode]:
    db = SessionLocal()
    try:
        return list(db.scalars(select(FilmEpisode).where(FilmEpisode.series_id == uuid.UUID(series_id))
                               .order_by(FilmEpisode.number)))
    finally:
        db.close()


def test_duplicate_narration_is_found():
    shots = [SimpleNamespace(number=n, narration=t) for n, t in (
        (1, "Ketika malam gelap, tampak sebuah bintang di langit."),
        (2, ""),
        (3, "Ketika malam telah gelap, tampak sebuah bintang di langit."),
        (4, "Matahari terbit di ufuk timur dengan terang."),
    )]
    assert list(duplicate_problems(shots)) == [3]
    assert duplicate_problems(shots)[3][0] == "minor" and "adegan 1" in duplicate_problems(shots)[3][1]


def test_parse_review_rejects_unknown_shots():
    assert parse_review({"problems": [{"shot": 2, "note": "a", "severity": "minor"}, {"shot": 2, "note": "b"}]},
                        {1, 2}) == {2: ("major", "a b")}
    assert parse_review({"problems": [{"shot": 1, "note": "x", "severity": "Minor"}]}, {1}) == {1: ("minor", "x")}
    with pytest.raises(ValueError):
        parse_review({"problems": [{"shot": 9, "note": "x"}]}, {1, 2})


def test_passing_script_is_approved_and_the_chain_stops_at_two_ready(client, owner_headers, business, monkeypatch,
                                                                     notices):
    _auto(monkeypatch, [*_clean_run(), PASS, *_clean_run(), PASS])
    series = _approved_series(client, owner_headers, business, n=3)
    assert _next(client, owner_headers, series["id"]).status_code in (200, 201)
    episodes = _episodes(series["id"])
    assert [(e.number, e.status) for e in episodes] == [(1, "approved"), (2, "approved")]
    assert episodes[0].approved_by_user_id is None and episodes[0].approved_at is not None
    assert "lolos pemeriksaan otomatis" in notices[0]
    assert "REFERENCES" in prompts[7] and "SCRIPT" in prompts[7]


def test_problem_is_fixed_then_approved(client, owner_headers, business, monkeypatch, notices):
    review = {"problems": [{"shot": 5, "note": "Narasi tidak menyebut pembicara."}]}
    fixed = {"shots": [_shot(5, False, narration="Abu Bakar berkata: tenanglah.")]}
    _auto(monkeypatch, [*_clean_run(), review, fixed, PASS, *_clean_run(), PASS])
    series = _approved_series(client, owner_headers, business, n=2)
    _next(client, owner_headers, series["id"])
    episode = _episodes(series["id"])[0]
    assert episode.status == "approved"
    db = SessionLocal()
    try:
        shot = db.scalar(select(FilmShot).where(FilmShot.episode_id == episode.id, FilmShot.number == 5))
        assert shot.narration == "Abu Bakar berkata: tenanglah." and "pembicara" in shot.owner_note
    finally:
        db.close()
    assert "2 putaran" in notices[0]


def test_three_failed_rounds_leave_it_to_the_owner(client, owner_headers, business, monkeypatch, notices):
    review = {"problems": [{"shot": 4, "note": "Klaim tidak didukung rujukan."}]}
    fixed = {"shots": [_shot(4, False)]}
    _auto(monkeypatch, [*_clean_run(), review, fixed, review, fixed, review])
    series = _approved_series(client, owner_headers, business, n=2)
    _next(client, owner_headers, series["id"])
    episodes = _episodes(series["id"])
    assert [(e.number, e.status) for e in episodes] == [(1, "needs_approval")]
    assert "belum lolos" in notices[-1] and "Adegan 4" in notices[-1]


def test_switched_off_series_waits_for_the_owner(client, owner_headers, business, monkeypatch, notices):
    _auto(monkeypatch, _clean_run())
    series = _approved_series(client, owner_headers, business, n=2)
    off = client.patch(f"/api/v1/films/series/{series['id']}", headers=owner_headers, json={"auto_approve": False})
    assert off.status_code == 200 and off.json()["auto_approve"] is False
    _next(client, owner_headers, series["id"])
    assert [e.status for e in _episodes(series["id"])] == ["needs_approval"]
    assert len(prompts) == 7 and notices == []


def test_prompt_allows_salaf_tafsir_and_quranic_sequence():
    episode = _Ep(number=1, title="t", lesson="l", refs=[])
    text = review_prompt(episode, [])
    assert "Ibnu Katsir" in text and "not repetition" in text and '"severity"' in text
    assert "Ka'bah building" in text and "in other words" in text and "No real story" in text


def test_minor_notes_left_in_the_last_round_do_not_block(client, owner_headers, business, monkeypatch, notices):
    review = {"problems": [{"shot": 4, "severity": "minor", "note": "Kalimat agak panjang."}]}
    fixed = {"shots": [_shot(4, False)]}
    _auto(monkeypatch, [*_clean_run(), review, fixed, review, fixed, review])
    series = _approved_series(client, owner_headers, business, n=1)
    _next(client, owner_headers, series["id"])
    assert [(e.number, e.status) for e in _episodes(series["id"])] == [(1, "approved")]
    assert "3 putaran" in notices[0] and "Catatan ringan" in notices[0] and "Adegan 4" in notices[0]
