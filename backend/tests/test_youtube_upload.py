from __future__ import annotations

from app.integrations import youtube as yt_module


class _Resp:
    def __init__(self, status=200, payload=None, headers=None):
        self.status_code = status
        self._payload = payload or {}
        self.headers = headers or {}
        self.text = ""

    def json(self):
        return self._payload


class _FakeClient:
    calls: list[dict] = []

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, **kwargs):
        _FakeClient.calls.append({"method": "post", "url": url, **kwargs})
        if "thumbnails/set" in url:
            return _Resp(payload={"items": [{"default": {}}]})
        return _Resp(headers={"Location": "https://upload.example/session"})

    def put(self, url, **kwargs):
        _FakeClient.calls.append({"method": "put", "url": url, **kwargs})
        return _Resp(payload={"id": "vid123", "status": {"privacyStatus": "private"}})


def _adapter():
    cls = next(
        obj for obj in vars(yt_module).values()
        if isinstance(obj, type) and hasattr(obj, "upload_video") and hasattr(obj, "set_thumbnail")
    )
    return cls.__new__(cls)


def test_upload_declares_ai_media_category_and_language(monkeypatch, tmp_path):
    _FakeClient.calls = []
    monkeypatch.setattr(yt_module.httpx, "Client", _FakeClient)
    video = tmp_path / "v.mp4"
    video.write_bytes(b"mp4")
    result = _adapter().upload_video(
        "tok", file_path=video, title="Judul", description="Desk", tags=["sejarah"],
        category_id="27", language="id",
    )
    assert result["video_id"] == "vid123"
    meta = _FakeClient.calls[0]["json"]
    assert meta["status"]["containsSyntheticMedia"] is True
    assert meta["status"]["privacyStatus"] == "private"
    assert meta["snippet"]["categoryId"] == "27" and meta["snippet"]["defaultAudioLanguage"] == "id"


def test_set_thumbnail_posts_image_and_rejects_oversize(monkeypatch, tmp_path):
    import pytest

    from app.core.errors import ExternalServiceError

    _FakeClient.calls = []
    monkeypatch.setattr(yt_module.httpx, "Client", _FakeClient)
    thumb = tmp_path / "t.png"
    thumb.write_bytes(b"png")
    _adapter().set_thumbnail("tok", "vid123", thumb)
    call = _FakeClient.calls[0]
    assert call["params"]["videoId"] == "vid123" and call["headers"]["Content-Type"] == "image/png"
    big = tmp_path / "big.jpg"
    big.write_bytes(b"x" * (2 * 1024 * 1024 + 1))
    with pytest.raises(ExternalServiceError):
        _adapter().set_thumbnail("tok", "vid123", big)


class _ApiClient:
    calls: list[dict] = []
    video = {"snippet": {"title": "Lama", "description": "D", "tags": ["a"], "categoryId": "27",
                         "defaultAudioLanguage": "id"},
             "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}
    playlists: list[dict] = []
    playlist_items: list[dict] = []

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def request(self, method, url, params=None, headers=None, json=None):
        _ApiClient.calls.append({"method": method, "url": url, "params": params, "json": json})
        path = url.rsplit("/", 1)[-1]
        if method == "GET" and path == "videos":
            return _Resp(payload={"items": [_ApiClient.video]})
        if method == "GET" and path == "playlists":
            return _Resp(payload={"items": _ApiClient.playlists})
        if method == "POST" and path == "playlists":
            return _Resp(payload={"id": "PLnew"})
        if method == "GET" and path == "playlistItems":
            return _Resp(payload={"items": _ApiClient.playlist_items})
        return _Resp(payload={"ok": True})


def _resp_content(monkeypatch):
    monkeypatch.setattr(_Resp, "content", b"{}", raising=False)


def test_manage_calls_merge_existing_fields(monkeypatch):
    _resp_content(monkeypatch)
    _ApiClient.calls = []
    monkeypatch.setattr(yt_module.httpx, "Client", _ApiClient)
    adapter = _adapter()
    adapter.update_video("tok", "vid", title="Baru")
    put = _ApiClient.calls[-1]
    assert put["method"] == "PUT" and put["json"]["snippet"] == {
        "title": "Baru", "description": "D", "tags": ["a"], "categoryId": "27", "defaultAudioLanguage": "id"}

    from datetime import datetime, timezone
    adapter.set_video_status("tok", "vid", privacy="public")
    assert _ApiClient.calls[-1]["json"]["status"] == {
        "privacyStatus": "public", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}
    adapter.set_video_status("tok", "vid", privacy="public", publish_at=datetime(2026, 12, 8, 12, tzinfo=timezone.utc))
    status = _ApiClient.calls[-1]["json"]["status"]
    assert status["privacyStatus"] == "private" and status["publishAt"] == "2026-12-08T12:00:00.000Z"


def test_playlist_reuse_and_no_duplicates(monkeypatch):
    _resp_content(monkeypatch)
    _ApiClient.calls = []
    monkeypatch.setattr(yt_module.httpx, "Client", _ApiClient)
    adapter = _adapter()
    _ApiClient.playlists = [{"id": "PL1", "snippet": {"title": "Kerajaan Nusantara"}}]
    assert adapter.find_or_create_playlist("tok", "kerajaan nusantara") == "PL1"
    _ApiClient.playlists = []
    assert adapter.find_or_create_playlist("tok", "Pahlawan") == "PLnew"
    _ApiClient.playlist_items = [{"contentDetails": {"videoId": "vid"}}]
    assert adapter.add_to_playlist("tok", "PL1", "vid") == "already_there"
    _ApiClient.playlist_items = []
    assert adapter.add_to_playlist("tok", "PL1", "vid") == "added"


def test_manage_requires_reconnect_without_scope():
    import pytest

    from app.core.errors import IntegrationNotConfiguredError
    from app.models.social import SocialAccount
    from app.services.youtube import YouTubeService

    service = YouTubeService.__new__(YouTubeService)
    account = SocialAccount(scopes=["https://www.googleapis.com/auth/youtube.upload"], status="connected")
    with pytest.raises(IntegrationNotConfiguredError):
        service._manage_token(account)


def test_reconnect_moves_pending_posts_and_settings(business):
    import uuid as _uuid

    from sqlalchemy import select

    from app.core.database import SessionLocal
    from app.models.social import SocialAccount, SocialPlatform, SocialPost, SocialPostPlatform
    from app.services.social import SocialService

    db = SessionLocal()
    try:
        business_id = _uuid.UUID(business["id"])
        platform = db.scalar(select(SocialPlatform).where(SocialPlatform.key == "youtube"))
        old = SocialAccount(business_id=business_id, platform_id=platform.id, platform_key="youtube",
                            external_id="UC123", status="connected",
                            meta={"category_id": "27", "language": "id", "channel_id": "UC123"})
        new = SocialAccount(business_id=business_id, platform_id=platform.id, platform_key="youtube",
                            external_id="UC123", status="awaiting_authorization", meta={})
        db.add_all([old, new])
        db.flush()
        post = SocialPost(business_id=business_id, title="Majapahit", status="pending_approval")
        db.add(post)
        db.flush()
        target = SocialPostPlatform(social_post_id=post.id, social_account_id=old.id, platform_key="youtube",
                                    status="pending_approval")
        db.add(target)
        db.commit()

        carried = SocialService(db)._adopt_previous_accounts(new, "UC123")
        db.commit()
        assert carried == {"category_id": "27", "language": "id"}
        db.refresh(target)
        db.refresh(old)
        assert target.social_account_id == new.id
        assert old.status == "disconnected"
    finally:
        db.close()


def test_retention_refreshes_connected_and_deletes_stale_disconnected(business, monkeypatch):
    import uuid as _uuid
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import select

    from app.core.database import SessionLocal
    from app.models.social import SocialAccount, SocialPlatform
    from app.models.youtube import YouTubeChannel, YouTubeVideo
    from app.services import youtube as yt_service

    synced: list = []
    monkeypatch.setattr(yt_service.YouTubeService, "sync_channel", lambda self, account: synced.append(account.id))
    db = SessionLocal()
    try:
        business_id = _uuid.UUID(business["id"])
        platform = db.scalar(select(SocialPlatform).where(SocialPlatform.key == "youtube"))
        live = SocialAccount(business_id=business_id, platform_id=platform.id, platform_key="youtube",
                             external_id="UClive", status="connected")
        gone = SocialAccount(business_id=business_id, platform_id=platform.id, platform_key="youtube",
                             external_id="UCgone", status="disconnected",
                             meta={"category_id": "27", "title": "Old channel", "subscriber_count": 5})
        recent = SocialAccount(business_id=business_id, platform_id=platform.id, platform_key="youtube",
                               external_id="UCrecent", status="disconnected")
        db.add_all([live, gone, recent])
        db.flush()
        stale_channel = YouTubeChannel(business_id=business_id, social_account_id=gone.id, channel_id="UCgone-ch")
        recent_channel = YouTubeChannel(business_id=business_id, social_account_id=recent.id, channel_id="UCrecent-ch")
        db.add_all([stale_channel, recent_channel])
        db.flush()
        db.add(YouTubeVideo(channel_id=stale_channel.id, business_id=business_id, video_id="v-stale", title="t"))
        db.commit()

        result = yt_service.enforce_youtube_data_retention(db, now=datetime.now(timezone.utc) + timedelta(days=0))
        assert live.id in synced and result["channels_deleted"] == 0  # nothing is 30 days old yet

        result = yt_service.enforce_youtube_data_retention(db, now=datetime.now(timezone.utc) + timedelta(days=31))
        assert result["channels_deleted"] >= 2
        assert db.scalar(select(YouTubeChannel).where(YouTubeChannel.channel_id == "UCgone-ch")) is None
        assert db.scalar(select(YouTubeVideo).where(YouTubeVideo.video_id == "v-stale")) is None
        db.refresh(gone)
        assert gone.meta == {"category_id": "27"} and gone.followers == 0
    finally:
        db.close()
