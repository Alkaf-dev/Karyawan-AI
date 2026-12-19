from __future__ import annotations

from pathlib import Path

from app.integrations.youtube import YouTubeAdapter


class _Response:
    def __init__(self, status_code=200, headers=None, data=None):
        self.status_code = status_code
        self.headers = headers or {}
        self._data = data or {}
        self.text = ""

    def json(self):
        return self._data


def _capture_upload(monkeypatch, tmp_path: Path, **kwargs) -> dict:
    sent: dict = {}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, params=None, headers=None, json=None):
            sent["metadata"] = json
            return _Response(headers={"Location": "https://upload.example/x"})

        def put(self, url, content=None, headers=None):
            return _Response(data={"id": "vid123", "status": {"privacyStatus": "private"}})

    monkeypatch.setattr("app.integrations.youtube.httpx.Client", FakeClient)
    video = tmp_path / "v.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypmp42")
    result = YouTubeAdapter().upload_video("token", file_path=video, title="T", description="D", tags=[], **kwargs)
    assert result["video_id"] == "vid123"
    return sent["metadata"]


def test_upload_video_marks_made_for_kids(monkeypatch, tmp_path):
    assert _capture_upload(monkeypatch, tmp_path, made_for_kids=True)["status"]["selfDeclaredMadeForKids"] is True
    assert _capture_upload(monkeypatch, tmp_path)["status"]["selfDeclaredMadeForKids"] is False
