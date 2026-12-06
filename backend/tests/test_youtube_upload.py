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
