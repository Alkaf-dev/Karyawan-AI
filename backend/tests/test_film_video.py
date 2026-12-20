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


# ------------------------------------------------------------------ assembly

import uuid  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.core.errors import ValidationError  # noqa: E402
from app.models.content import ContentAsset  # noqa: E402
from app.models.film import FilmEpisode, FilmShot  # noqa: E402
from app.services import film_video  # noqa: E402
from app.services.film_video import (  # noqa: E402
    FilmVideoEditor, assembly_command, narration_cues, subtitle_events, subtitle_file, tempo_for,
)


def test_narration_cues_skip_empty_and_offset():
    shots = [SimpleNamespace(number=n, narration=t, start_seconds=(n - 1) * 8)
             for n, t in ((1, ""), (2, " Kisah dimulai. "), (3, "   "))]
    assert narration_cues(shots) == [(2, "Kisah dimulai.", 8.3)]


def test_tempo_caps_at_1_3():
    assert tempo_for(7.0) == 1.0
    assert tempo_for(9.0) == 1.2
    assert tempo_for(20.0) == 1.3


def test_assembly_command_shape():
    out = Path("out.mp4")
    command = assembly_command(
        [Path("a.mp4"), Path("b.mp4")], [8.0, 8.0], [True, False], [(Path("n.mp3"), 8.3, 1.2)], out
    )
    graph = command[command.index("-filter_complex") + 1]
    for piece in ("concat=n=2:v=1:a=1", "anullsrc", "adelay=8300|8300", "atempo=1.2", "sidechaincompress",
                  "scale=1280:720", "fps=30"):
        assert piece in graph, piece
    assert "libx264" in command and command[-1] == str(out)
    assert command.count("-i") == 3


def _episode_with_clips(client, owner_headers, business, monkeypatch, skip: int | None = None) -> str:
    from app.services.storage import get_storage
    from tests.test_film_flow import _approved_episode

    _series, episode = _approved_episode(client, owner_headers, business, monkeypatch, pictures=False)
    storage = get_storage()
    db = SessionLocal()
    try:
        row = db.get(FilmEpisode, uuid.UUID(episode["id"]))
        for shot in db.scalars(select(FilmShot).where(FilmShot.episode_id == row.id)):
            if shot.number == skip:
                continue
            url, _path = storage.save_bytes(b"\x00\x00\x00\x18ftypisom", f"c{shot.number}.mp4", subdir="clips")
            asset = ContentAsset(project_id=row.project_id, business_id=row.business_id, asset_type="clip",
                                 name="c", storage_url=url, mime_type="video/mp4", meta={})
            db.add(asset)
            db.flush()
            shot.clip_asset_id = asset.id
            shot.narration = "Narasi pendek." if shot.number in (3, 4) else ""
        db.commit()
    finally:
        db.close()
    return episode["id"]


from sqlalchemy import select  # noqa: E402


def test_assemble_needs_every_clip(client, owner_headers, business, monkeypatch):
    episode_id = _episode_with_clips(client, owner_headers, business, monkeypatch, skip=5)
    db = SessionLocal()
    try:
        with pytest.raises(ValidationError, match="5"):
            FilmVideoEditor(db).assemble(db.get(FilmEpisode, uuid.UUID(episode_id)))
    finally:
        db.close()


def test_assemble_runs_tts_per_narrated_shot(client, owner_headers, business, monkeypatch, tmp_path):
    episode_id = _episode_with_clips(client, owner_headers, business, monkeypatch)
    spoken: list[dict] = []
    commands: list[list[str]] = []

    def fake_tts(self, text, **kwargs):
        spoken.append({"text": text, **kwargs})
        path = tmp_path / f"{kwargs['filename_prefix']}.mp3"
        path.write_bytes(b"ID3")
        return "/media/x.mp3", path

    def fake_ffmpeg(self, command, expected, timeout):
        commands.append(command)
        expected.write_bytes(b"video")

    monkeypatch.setattr("app.services.media.MediaService.synthesize_speech", fake_tts)
    monkeypatch.setattr("app.services.media.MediaService._run_ffmpeg", fake_ffmpeg)
    monkeypatch.setattr(film_video, "probe_duration_seconds", lambda path: 8.0)
    monkeypatch.setattr(film_video, "has_audio_stream", lambda path: True)
    steps: list[str] = []
    db = SessionLocal()
    try:
        url, path = FilmVideoEditor(db).assemble(db.get(FilmEpisode, uuid.UUID(episode_id)), on_step=steps.append)
        assert path.exists() and url
        video = db.scalar(select(ContentAsset).where(ContentAsset.storage_url == url))
        assert video.asset_type == "video"
    finally:
        db.close()
    assert steps == ["narration", "assembly"]
    assert len(spoken) == 2 and all(s["voice"] == settings.film_narrator_voice for s in spoken)
    assert spoken[0]["instructions"] == settings.film_narrator_instructions
    graph = commands[0][commands[0].index("-filter_complex") + 1]
    assert "concat=n=38" in graph and "adelay=16300|16300" in graph and "atempo=1.067" in graph
    assert "ass=" in graph and commands[0][commands[0].index("-map") + 1] == "[vsub]"


def test_subtitles_follow_narration_and_dialogue():
    shots = [
        SimpleNamespace(number=1, narration="", dialogue={"speaker": "UMAR", "tone": "x", "line": "Kek, benarkah?"}),
        SimpleNamespace(number=2, narration="Malam itu gelap.", dialogue=None),
        SimpleNamespace(number=3, narration="", dialogue=None),
    ]
    events = subtitle_events(shots, {1: 0.0, 2: 8.0, 3: 16.0}, {1: 8.0, 2: 8.0, 3: 8.0}, {2: (8.3, 11.0)})
    assert events == [(0.5, 7.7, "Kek, benarkah?"), (8.3, 11.0, "Malam itu gelap.")]
    script = subtitle_file(events + [(3700.0, 3701.5, "a {b} c")])
    assert "PlayResX: 1280" in script and "DejaVu Sans" in script
    assert "Dialogue: 0,0:00:00.50,0:00:07.70,Default,,0,0,0,,Kek, benarkah?" in script
    assert "1:01:40.00,1:01:41.50" in script and "a (b) c" in script


def test_assembly_command_burns_subtitles():
    command = assembly_command([Path("a.mp4")], [8.0], [True], [], Path("o.mp4"), Path("/tmp/x/subtitles.ass"))
    graph = command[command.index("-filter_complex") + 1]
    assert "[vcat]ass=/tmp/x/subtitles.ass[vsub]" in graph
    assert command[command.index("-map") + 1] == "[vsub]"
    plain = assembly_command([Path("a.mp4")], [8.0], [True], [], Path("o.mp4"))
    assert "ass=" not in plain[plain.index("-filter_complex") + 1]
