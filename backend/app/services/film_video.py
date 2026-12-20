"""Assemble an episode's approved Flow clips and an AI narrator into one video (the video editor's job)."""
from __future__ import annotations

import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ValidationError
from app.models.film import FilmEpisode, FilmShot
from app.services.media import MediaService, ffprobe_available, probe_duration_seconds

NARRATION_OFFSET = 0.3
NARRATION_ROOM = 7.5
MAX_TEMPO = 1.3
WIDTH, HEIGHT, FPS = 1280, 720, 30
ASSEMBLY_TIMEOUT = 1800
_STEREO = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
DIALOGUE_LEAD, DIALOGUE_TAIL = 0.5, 0.3
SUBTITLE_STYLE = (
    "Style: Default,DejaVu Sans,34,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,"
    "-1,0,0,0,100,100,0,0,1,2.5,1,2,80,80,44,1"
)


def narration_cues(shots: list[FilmShot]) -> list[tuple[int, str, float]]:
    """(shot number, narration, start in seconds) for every shot that has narration."""
    return [
        (s.number, s.narration.strip(), s.start_seconds + NARRATION_OFFSET)
        for s in shots
        if (s.narration or "").strip()
    ]


def tempo_for(duration: float, room: float = NARRATION_ROOM) -> float:
    if duration <= room:
        return 1.0
    return round(min(duration / room, MAX_TEMPO), 3)


def has_audio_stream(path: Path) -> bool:
    if not ffprobe_available():
        return True
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0",
             str(path)],
            capture_output=True, text=True, timeout=60,
        )
    except subprocess.SubprocessError:
        return True
    return bool(result.stdout.strip())


def subtitle_events(
    shots: list[FilmShot],
    starts: dict[int, float],
    durations: dict[int, float],
    narration: dict[int, tuple[float, float]],
) -> list[tuple[float, float, str]]:
    """(start s, end s, text): narration while the narrator speaks; dialogue over its shot (its exact timing in
    the Flow clip is unknown)."""
    events: list[tuple[float, float, str]] = []
    for s in shots:
        start, length = starts[s.number], durations[s.number]
        line = (s.dialogue or {}).get("line", "").strip() if isinstance(s.dialogue, dict) else ""
        if line:
            events.append((start + DIALOGUE_LEAD, max(start + DIALOGUE_LEAD + 1.0, start + length - DIALOGUE_TAIL),
                           line))
        if s.number in narration and (s.narration or "").strip():
            begin, end = narration[s.number]
            events.append((begin, end, s.narration.strip()))
    return sorted(events)


def _ass_time(seconds: float) -> str:
    centis = int(round(max(0.0, seconds) * 100))
    hours, rest = divmod(centis, 360000)
    minutes, rest = divmod(rest, 6000)
    secs, cs = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def _ass_text(text: str) -> str:
    return " ".join(text.replace("\\", " ").replace("{", "(").replace("}", ")").split())


def subtitle_file(events: list[tuple[float, float, str]]) -> str:
    """An ASS subtitle script: white bold text with a dark outline, bottom centre, wrapped by libass."""
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {WIDTH}", f"PlayResY: {HEIGHT}", "WrapStyle: 0", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        SUBTITLE_STYLE, "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for start, end, text in events:
        lines.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Default,,0,0,0,,{_ass_text(text)}")
    return "\n".join(lines) + "\n"


def assembly_command(
    clips: list[Path],
    durations: list[float],
    has_audio: list[bool],
    cues: list[tuple[Path, float, float]],
    output: Path,
    subtitles: Path | None = None,
) -> list[str]:
    """FFmpeg command: clips normalized and joined, narration cues (path, start s, tempo) laid on top, clip
    sound ducked while the narrator speaks."""
    command = ["ffmpeg", "-y"]
    for clip in clips:
        command += ["-i", str(clip)]
    for audio, _start, _tempo in cues:
        command += ["-i", str(audio)]
    parts: list[str] = []
    joined = ""
    for i, duration in enumerate(durations):
        parts.append(
            f"[{i}:v]trim=duration={duration:.3f},setpts=PTS-STARTPTS,"
            f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
            f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={FPS},format=yuv420p[v{i}]"
        )
        if has_audio[i]:
            parts.append(f"[{i}:a]{_STEREO},apad,atrim=duration={duration:.3f},asetpts=PTS-STARTPTS[a{i}]")
        else:
            parts.append(f"anullsrc=r=44100:cl=stereo,atrim=duration={duration:.3f}[a{i}]")
        joined += f"[v{i}][a{i}]"
    parts.append(f"{joined}concat=n={len(clips)}:v=1:a=1[vcat][acat]")
    video = "[vcat]"
    if subtitles is not None:
        # a temp path on the worker (/tmp/...) has no characters the filter syntax would need escaped
        parts.append(f"[vcat]ass={subtitles.as_posix()}[vsub]")
        video = "[vsub]"
    if cues:
        labels = ""
        for j, (_audio, start, tempo) in enumerate(cues):
            delay = int(round(start * 1000))
            parts.append(f"[{len(clips) + j}:a]{_STEREO},atempo={tempo},adelay={delay}|{delay}[n{j}]")
            labels += f"[n{j}]"
        if len(cues) == 1:
            parts.append(f"{labels}anull[narr]")
        else:
            parts.append(f"{labels}amix=inputs={len(cues)}:normalize=0:dropout_transition=0[narr]")
        parts.append("[narr]asplit=2[narr1][narrsc]")
        parts.append("[acat][narrsc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[duck]")
        parts.append("[duck][narr1]amix=inputs=2:normalize=0:duration=first[aout]")
    else:
        parts.append("[acat]anull[aout]")
    command += [
        "-filter_complex", ";".join(parts),
        "-map", video, "-map", "[aout]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
        str(output),
    ]
    return command


class FilmVideoEditor:
    def __init__(self, db: Session):
        self.db = db
        self.media = MediaService(db)

    def _clip_path(self, shot: FilmShot) -> Path:
        from app.models.content import ContentAsset
        from app.services.content_factory import _local_path_from_url

        asset = self.db.get(ContentAsset, shot.clip_asset_id) if shot.clip_asset_id else None
        path = _local_path_from_url(self.media.storage, asset.storage_url) if asset else None
        if path is None or not path.exists():
            raise ValidationError(f"Berkas klip adegan {shot.number} tidak ditemukan.")
        return path

    def assemble(self, episode: FilmEpisode, on_step: Callable[[str], None] | None = None) -> tuple[str, Path]:
        from app.models.content import ContentAsset

        shots = list(self.db.scalars(
            select(FilmShot).where(FilmShot.episode_id == episode.id).order_by(FilmShot.number)))
        missing = [s.number for s in shots if not s.clip_asset_id or s.approval != "approved"]
        if not shots or missing:
            raise ValidationError("Klip belum lengkap untuk adegan " + ", ".join(map(str, missing or [0])) + ".")
        clips = [self._clip_path(s) for s in shots]
        durations = [probe_duration_seconds(p) or 8.0 for p in clips]
        audio = [has_audio_stream(p) for p in clips]
        starts = {s.number: sum(durations[:i]) for i, s in enumerate(shots)}
        room = {s.number: max(1.0, min(NARRATION_ROOM, durations[i] - 0.5)) for i, s in enumerate(shots)}

        if on_step:
            on_step("narration")
        cues: list[tuple[Path, float, float]] = []
        spans: dict[int, tuple[float, float]] = {}
        for number, text, _planned in narration_cues(shots):
            _url, path = self.media.synthesize_speech(
                text,
                business_id=episode.business_id,
                voice=settings.film_narrator_voice,
                filename_prefix=f"film-ep{episode.number:02d}-shot{number:02d}",
                instructions=settings.film_narrator_instructions,
            )
            spoken = probe_duration_seconds(path) or 0.0
            tempo = tempo_for(spoken, room[number])
            begin = starts[number] + NARRATION_OFFSET
            cues.append((path, begin, tempo))
            spans[number] = (begin, begin + max(1.0, spoken / tempo))

        if on_step:
            on_step("assembly")
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / f"film-episode-{episode.number:02d}.mp4"
            subtitles = None
            if settings.film_subtitles:
                lengths = {s.number: durations[i] for i, s in enumerate(shots)}
                events = subtitle_events(shots, starts, lengths, spans)
                if events:
                    subtitles = Path(tmp) / "subtitles.ass"
                    subtitles.write_text(subtitle_file(events), encoding="utf-8")
            self.media._run_ffmpeg(
                assembly_command(clips, durations, audio, cues, output, subtitles), output, ASSEMBLY_TIMEOUT)
            url, stored = self.media.persist_render(output, subdir="videos")
        self.db.add(ContentAsset(
            project_id=episode.project_id, business_id=episode.business_id, asset_type="video",
            name=f"Episode {episode.number}: {episode.title}"[:300], storage_url=url, mime_type="video/mp4",
            meta={"film_episode_id": str(episode.id), "ai_generated": True},
        ))
        self.db.commit()
        return url, stored
