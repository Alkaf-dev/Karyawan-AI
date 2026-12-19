from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.film import FilmShot, TelegramLink, TelegramState
from app.models.user import Notification, User
from app.services.film_reminders import afternoon_reminder, morning_reminder, notify_owner
from app.services.telegram import TelegramService
from test_film_flow import _approved_episode, _clean_film_jobs  # noqa: F401  (autouse fixture)


class FakeResponse:
    def __init__(self, data=None):
        self._data = data or {"ok": True, "result": []}

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


@pytest.fixture
def telegram(monkeypatch):
    monkeypatch.setattr(settings, "telegram_bot_token", "TESTTOKEN")
    monkeypatch.setattr(settings, "telegram_bot_username", "sirah_bot")
    sent: list[dict] = []
    updates: list[dict] = []
    gets: list[dict] = []

    def fake_post(url, json=None, timeout=None, **kw):
        sent.append({"url": url, **(json or {})})
        return FakeResponse()

    def fake_get(url, params=None, timeout=None, **kw):
        gets.append(dict(params or {}))
        return FakeResponse({"ok": True, "result": list(updates)})

    monkeypatch.setattr("app.services.telegram.httpx.post", fake_post)
    monkeypatch.setattr("app.services.telegram.httpx.get", fake_get)
    return {"sent": sent, "updates": updates, "gets": gets}


def _owner(db):
    return db.scalar(select(User).where(User.email == "owner@example.com"))


def _link_owner(chat_id="777"):
    db = SessionLocal()
    try:
        owner = _owner(db)
        link = db.scalar(select(TelegramLink).where(TelegramLink.user_id == owner.id))
        if link is None:
            link = TelegramLink(user_id=owner.id)
            db.add(link)
        link.chat_id = chat_id
        link.linked_at = datetime.now(timezone.utc)
        db.commit()
    finally:
        db.close()


def _unlink_owner():
    db = SessionLocal()
    try:
        for link in db.scalars(select(TelegramLink)):
            db.delete(link)
        db.commit()
    finally:
        db.close()


@pytest.fixture(autouse=True)
def _clean_links():
    _unlink_owner()
    yield
    _unlink_owner()


def _owner_notifications(business_id):
    db = SessionLocal()
    try:
        return list(db.scalars(select(Notification).where(Notification.business_id == uuid.UUID(business_id))))
    finally:
        db.close()


def test_start_code_links_the_chat(client, owner_headers, telegram):
    link = client.post("/api/v1/films/telegram/link", headers=owner_headers)
    assert link.status_code == 200, link.text
    body = link.json()
    assert len(body["code"]) == 8 and body["code"].isalnum() and body["code"] == body["code"].upper()
    assert body["deep_link"] == f"https://t.me/sirah_bot?start={body['code']}"
    status = client.get("/api/v1/films/telegram/status", headers=owner_headers).json()
    assert status == {"enabled": True, "linked": False}

    telegram["updates"].append(
        {"update_id": 41, "message": {"chat": {"id": 777}, "text": f"/start {body['code']}"}}
    )
    db = SessionLocal()
    try:
        assert TelegramService(db).poll() == 1
        assert db.scalar(select(TelegramState)).update_offset == 42
        owner = _owner(db)
        stored = db.scalar(select(TelegramLink).where(TelegramLink.user_id == owner.id))
        assert stored.chat_id == "777" and stored.linked_at is not None and stored.link_code is None
    finally:
        db.close()
    assert telegram["gets"][-1]["offset"] == 0
    assert [m["chat_id"] for m in telegram["sent"]] == ["777"]
    assert telegram["sent"][0]["text"] == "Tersambung ✅ Pengingat Film Sirah akan dikirim ke sini."
    assert telegram["sent"][0]["disable_web_page_preview"] is True
    assert client.get("/api/v1/films/telegram/status", headers=owner_headers).json()["linked"] is True


def test_expired_code_is_ignored(client, owner_headers, telegram):
    code = client.post("/api/v1/films/telegram/link", headers=owner_headers).json()["code"]
    db = SessionLocal()
    try:
        link = db.scalar(select(TelegramLink).where(TelegramLink.link_code == code))
        link.code_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    finally:
        db.close()
    telegram["updates"].append({"update_id": 90, "message": {"chat": {"id": 555}, "text": f"/start {code}"}})
    db = SessionLocal()
    try:
        assert TelegramService(db).poll() == 0
        assert db.scalar(select(TelegramState)).update_offset >= 91
        assert db.scalar(select(TelegramLink).where(TelegramLink.chat_id == "555")) is None
    finally:
        db.close()
    # the chat is told the code no longer works and where to get a new one
    assert [m["chat_id"] for m in telegram["sent"]] == ["555"]
    assert "tidak berlaku" in telegram["sent"][0]["text"] and "Integrations" in telegram["sent"][0]["text"]


def test_bare_start_gets_instructions_and_other_text_is_ignored(client, owner_headers, telegram):
    telegram["updates"].extend(
        [
            {"update_id": 120, "message": {"chat": {"id": 321}, "text": "/start"}},
            {"update_id": 121, "message": {"chat": {"id": 321}, "text": "halo"}},
        ]
    )
    db = SessionLocal()
    try:
        assert TelegramService(db).poll() == 0  # nothing linked
        assert db.scalar(select(TelegramState)).update_offset >= 122
        assert db.scalar(select(TelegramLink).where(TelegramLink.chat_id == "321")) is None
    finally:
        db.close()
    assert [m["chat_id"] for m in telegram["sent"]] == ["321"]  # one reply, to /start only
    text = telegram["sent"][0]["text"]
    assert "Hubungkan Telegram" in text and "Integrations" in text and "/start KODE" in text


def _mark_done(episode_id, numbers):
    db = SessionLocal()
    try:
        for shot in db.scalars(select(FilmShot).where(FilmShot.episode_id == uuid.UUID(episode_id))):
            if shot.number in numbers:
                shot.clip_asset_id = uuid.uuid4()
        db.commit()
    finally:
        db.close()


NOW = datetime(2026, 12, 12, 0, 0, tzinfo=timezone.utc)  # 07:00 WIB


def test_morning_reminder_lists_today_shots(client, owner_headers, business, monkeypatch, telegram):
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch)
    _mark_done(episode["id"], set(range(1, 11)))
    _link_owner("777")
    db = SessionLocal()
    try:
        assert morning_reminder(db, NOW, uuid.UUID(business["id"])) == 1
    finally:
        db.close()
    assert len(telegram["sent"]) == 1
    text = telegram["sent"][0]["text"]
    assert telegram["sent"][0]["chat_id"] == "777"
    assert "adegan 11, 12, 13, 14, 15 (5 klip) · progres 10/38" in text
    assert f"/films?episode={episode['id']}" in text
    assert any(n.message == text for n in _owner_notifications(business["id"]))


def test_afternoon_reminder_only_when_quota_unfinished(client, owner_headers, business, monkeypatch, telegram):
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch)
    bid = uuid.UUID(business["id"])
    db = SessionLocal()
    try:
        assert afternoon_reminder(db, NOW, bid) == 1  # nothing uploaded yet
    finally:
        db.close()
    _mark_done(episode["id"], {1, 2, 3, 4, 5})
    _link_owner("777")
    db = SessionLocal()
    try:
        assert afternoon_reminder(db, NOW, bid) == 0
    finally:
        db.close()
    assert telegram["sent"] == []
    db = SessionLocal()
    try:
        shot = db.scalar(select(FilmShot).where(FilmShot.episode_id == uuid.UUID(episode["id"]), FilmShot.number == 3))
        shot.clip_asset_id = None
        db.commit()
        assert afternoon_reminder(db, NOW, bid) == 1
    finally:
        db.close()
    assert "Masih ada 1 klip jatah hari ini yang belum diunggah: adegan 3." in telegram["sent"][0]["text"]


def test_reminders_survive_missing_or_failing_telegram(client, owner_headers, business, monkeypatch):
    series, episode = _approved_episode(client, owner_headers, business, monkeypatch)
    bid = uuid.UUID(business["id"])
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise RuntimeError("network down")

    monkeypatch.setattr("app.services.telegram.httpx.post", boom)
    monkeypatch.setattr(settings, "telegram_bot_token", "")
    db = SessionLocal()
    try:
        notify_owner(db, bid, "tanpa token")
    finally:
        db.close()
    assert calls == []
    assert [n.message for n in _owner_notifications(business["id"])] == ["tanpa token"]

    monkeypatch.setattr(settings, "telegram_bot_token", "TESTTOKEN")
    _link_owner("777")
    db = SessionLocal()
    try:
        notify_owner(db, bid, "telegram rusak")
        assert morning_reminder(db, NOW, bid) == 1
    finally:
        db.close()
    assert calls
    messages = [n.message for n in _owner_notifications(business["id"])]
    assert "telegram rusak" in messages and len(messages) == 3


def test_token_never_reaches_the_logs(monkeypatch, caplog):
    import logging

    import httpx

    monkeypatch.setattr(settings, "telegram_bot_token", "SECRETTOKEN123")

    def post(url, json=None, timeout=None, **kw):
        with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"ok": True}))) as c:
            return c.post(url, json=json)

    monkeypatch.setattr("app.services.telegram.httpx.post", post)
    caplog.set_level(logging.INFO)
    db = SessionLocal()
    try:
        assert TelegramService(db).send("1", "halo") is True
    finally:
        db.close()
    assert "SECRETTOKEN123" not in caplog.text


def test_notify_owner_without_owner_still_creates_notification():
    missing = uuid.uuid4()
    db = SessionLocal()
    try:
        notify_owner(db, missing, "tanpa pemilik")
        rows = list(db.scalars(select(Notification).where(Notification.business_id == missing)))
    finally:
        db.close()
    assert [(r.message, r.user_id) for r in rows] == [("tanpa pemilik", None)]


def test_a_linked_chat_is_told_it_is_already_linked(client, owner_headers, telegram):
    # Telegram's Start button sends "/start CODE" but shows only "/start"; typing the code again must not
    # say the code is wrong.
    code = client.post("/api/v1/films/telegram/link", headers=owner_headers).json()["code"]
    telegram["updates"].extend(
        [
            {"update_id": 200, "message": {"chat": {"id": 888}, "text": f"/start {code}"}},
            {"update_id": 201, "message": {"chat": {"id": 888}, "text": f"/start {code}"}},
            {"update_id": 202, "message": {"chat": {"id": 888}, "text": "/start"}},
        ]
    )
    db = SessionLocal()
    try:
        assert TelegramService(db).poll() == 1
    finally:
        db.close()
    texts = [m["text"] for m in telegram["sent"]]
    assert texts[0].startswith("Tersambung")
    assert len(texts) == 3 and all(t.startswith("Sudah tersambung") for t in texts[1:])
