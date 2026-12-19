from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from sqlalchemy import delete, select

from app.core.database import SessionLocal
from app.core.errors import ExternalServiceError
from app.models.film import FilmEpisode, FilmSeries
from app.models.social import SocialAccount, SocialPlatform
from app.services import film_publish
from app.services.film_publish import FilmPublisher, build_description


@pytest.fixture
def notices(monkeypatch):
    sent: list[str] = []
    monkeypatch.setattr("app.services.film_reminders.notify_owner", lambda db, bid, text, title="": sent.append(text))
    return sent


def _connect_youtube(business_id: str) -> None:
    db = SessionLocal()
    try:
        platform = db.scalar(select(SocialPlatform).where(SocialPlatform.key == "youtube"))
        db.add(SocialAccount(business_id=uuid.UUID(business_id), platform_id=platform.id, platform_key="youtube",
                             account_name="Film Sirah", external_id=f"ch-{uuid.uuid4().hex[:6]}", status="connected"))
        db.commit()
    finally:
        db.close()


def _disconnect_youtube(business_id: str) -> None:
    db = SessionLocal()
    try:
        db.execute(delete(SocialAccount).where(SocialAccount.business_id == uuid.UUID(business_id)))
        db.commit()
    finally:
        db.close()


class FakeAdapter:
    calls: list[dict] = []
    privacy = "public"
    fail: Exception | None = None

    def upload_video(self, token, **kwargs):
        if FakeAdapter.fail:
            raise FakeAdapter.fail
        FakeAdapter.calls.append({"token": token, **kwargs})
        return {"video_id": "abc123", "status": {"privacyStatus": FakeAdapter.privacy}}

    def find_or_create_playlist(self, token, title):
        return "PL1"

    def add_to_playlist(self, token, playlist_id, video_id):
        return "item"


@pytest.fixture
def youtube(monkeypatch, tmp_path):
    FakeAdapter.calls = []
    FakeAdapter.privacy = "public"
    FakeAdapter.fail = None
    monkeypatch.setattr("app.integrations.youtube.YouTubeAdapter", FakeAdapter)
    monkeypatch.setattr("app.integrations.base.get_access_token", lambda db, account: "tok")
    from app.services.storage import get_storage

    url, video = get_storage().save_bytes(b"video", "ep.mp4", subdir="videos")
    assembled: list[str] = []

    def fake_assemble(self, episode, on_step=None):
        assembled.append(str(episode.id))
        if on_step:
            on_step("narration")
            on_step("assembly")
        return url, video

    monkeypatch.setattr("app.services.film_video.FilmVideoEditor.assemble", fake_assemble)
    return assembled


def _episode(client, owner_headers, business, monkeypatch) -> str:
    from tests.test_film_flow import _approved_episode

    _series, episode = _approved_episode(client, owner_headers, business, monkeypatch, pictures=False)
    db = SessionLocal()
    try:
        row = db.get(FilmEpisode, uuid.UUID(episode["id"]))
        row.status = "clips_complete"
        row.lesson = "Hanya Allah yang pantas disembah."
        row.refs = [{"key": "R1", "label": "QS 6:74-75"}, {"key": "R2", "label": "Shahih Al-Bukhari no. 3653"}]
        db.commit()
    finally:
        db.close()
    return episode["id"]


def _row(episode_id: str) -> FilmEpisode:
    db = SessionLocal()
    try:
        return db.get(FilmEpisode, uuid.UUID(episode_id))
    finally:
        db.close()


def _run(episode_id: str, **kwargs) -> None:
    db = SessionLocal()
    try:
        FilmPublisher(db).run(uuid.UUID(episode_id), **kwargs)
    finally:
        db.close()


def test_publish_uploads_public_for_kids(client, owner_headers, business, monkeypatch, youtube, notices):
    episode_id = _episode(client, owner_headers, business, monkeypatch)
    _connect_youtube(business["id"])
    try:
        _run(episode_id)
    finally:
        _disconnect_youtube(business["id"])
    call = FakeAdapter.calls[0]
    assert call["privacy_status"] == "public" and call["made_for_kids"] is True
    assert call["category_id"] == "27" and call["language"] == "id" and call["contains_synthetic_media"] is True
    assert call["title"].startswith("Episode 1: ")
    row = _row(episode_id)
    assert row.video_status == "published" and row.youtube_video_id == "abc123" and row.youtube_privacy == "public"
    assert row.video_url.endswith("ep.mp4") and row.published_at is not None
    assert "https://youtu.be/abc123" in notices[-1] and "Private" not in notices[-1]


def test_private_lock_is_reported(client, owner_headers, business, monkeypatch, youtube, notices):
    episode_id = _episode(client, owner_headers, business, monkeypatch)
    FakeAdapter.privacy = "private"
    _connect_youtube(business["id"])
    try:
        _run(episode_id)
    finally:
        _disconnect_youtube(business["id"])
    assert _row(episode_id).youtube_privacy == "private"
    assert "Private" in notices[-1]


def test_no_youtube_account_fails_clearly(client, owner_headers, business, monkeypatch, youtube, notices):
    episode_id = _episode(client, owner_headers, business, monkeypatch)
    _run(episode_id)
    row = _row(episode_id)
    assert row.video_status == "failed" and "YouTube" in row.video_error
    assert youtube == [] and "gagal" in notices[-1]


def test_already_uploaded_is_not_uploaded_again(client, owner_headers, business, monkeypatch, youtube, notices):
    episode_id = _episode(client, owner_headers, business, monkeypatch)
    db = SessionLocal()
    try:
        db.get(FilmEpisode, uuid.UUID(episode_id)).youtube_video_id = "old1"
        db.commit()
    finally:
        db.close()
    _connect_youtube(business["id"])
    try:
        _run(episode_id)
    finally:
        _disconnect_youtube(business["id"])
    assert FakeAdapter.calls == [] and youtube == []
    assert "tidak diunggah ulang" in notices[-1]


def test_network_error_is_reraised_for_retry_then_recorded(
    client, owner_headers, business, monkeypatch, youtube, notices
):
    episode_id = _episode(client, owner_headers, business, monkeypatch)
    FakeAdapter.fail = ExternalServiceError("YouTube upload failed: quota")
    _connect_youtube(business["id"])
    try:
        with pytest.raises(ExternalServiceError):
            _run(episode_id, final_attempt=False)
        assert _row(episode_id).video_status == "retrying" and notices == []
        assert client.post(f"/api/v1/films/episodes/{episode_id}/publish", headers=owner_headers).status_code in (
            400, 409, 422)
        _run(episode_id)  # final attempt: recorded, not raised; the assembled video is reused
    finally:
        _disconnect_youtube(business["id"])
    assert len(youtube) == 1
    assert _row(episode_id).video_status == "failed" and "quota" in notices[-1]


def test_description_lists_refs(client, owner_headers, business, monkeypatch):
    episode_id = _episode(client, owner_headers, business, monkeypatch)
    db = SessionLocal()
    try:
        row = db.get(FilmEpisode, uuid.UUID(episode_id))
        text = build_description(row, db.get(FilmSeries, row.series_id))
    finally:
        db.close()
    assert "Pelajaran: Hanya Allah yang pantas disembah." in text
    assert "Rujukan:\n- QS 6:74-75\n- Shahih Al-Bukhari no. 3653" in text
    assert film_publish.AI_NOTE in text


def test_last_clip_queues_publish(client, owner_headers, business, monkeypatch, youtube, notices):
    from tests.test_film_flow import MP4, _approved_episode, _episode as _get_episode, _probe, _upload

    _series, episode = _approved_episode(client, owner_headers, business, monkeypatch, pictures=False)
    _probe(monkeypatch, 8.0)
    shots = _get_episode(client, owner_headers, episode["id"])["shots"]
    _connect_youtube(business["id"])
    try:
        for shot in shots[:-1]:
            assert _upload(client, owner_headers, shot["id"], MP4).status_code == 200
        assert youtube == []
        assert _upload(client, owner_headers, shots[-1]["id"], MP4).status_code == 200
    finally:
        _disconnect_youtube(business["id"])
    assert len(youtube) == 1 and len(FakeAdapter.calls) == 1
    pack = client.get(f"/api/v1/films/episodes/{episode['id']}/pack", headers=owner_headers).json()
    assert pack["episode"]["video_status"] == "published" and pack["episode"]["youtube_video_id"] == "abc123"


def test_retry_endpoint_only_when_failed(client, owner_headers, business, monkeypatch, youtube, notices):
    episode_id = _episode(client, owner_headers, business, monkeypatch)
    url = f"/api/v1/films/episodes/{episode_id}/publish"
    _run(episode_id)  # no YouTube account yet: failed
    assert _row(episode_id).video_status == "failed"
    _connect_youtube(business["id"])
    try:
        response = client.post(url, headers=owner_headers)
        assert response.status_code == 200, response.text
        assert response.json()["video_status"] == "published"
        again = client.post(url, headers=owner_headers)
        assert again.status_code in (400, 409, 422)
    finally:
        _disconnect_youtube(business["id"])
