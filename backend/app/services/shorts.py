"""YouTube Shorts cut from a finished story video, free of charge.

A Short reuses what the long video already has: a run of whole narration sentences (cut in the
narrator's pauses), the scene pictures and animated clips under them, and the script's own words
as big captions. The 16:9 pictures sit in a 9:16 frame over a blurred copy of themselves, with the
hook line on top. The moments and titles come from the free visual planner (Gemini); when it is
busy, the sections with animated scenes are taken instead. Nothing is published: the Shorts wait
in the project for the owner to review.
"""
from __future__ import annotations

import logging
import re
import subprocess
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, ProviderBusyError, ProviderNotConfiguredError, ValidationError
from app.models.business import Business
from app.models.content import ContentAsset, ContentProject, MediaFile
from app.services.content_factory import ContentFactory, _local_path_from_url, allocate_scene_seconds
from app.services.media import MediaService
from app.services.storage import get_storage

log = logging.getLogger(__name__)

SHORT_W, SHORT_H = 720, 1280
# The 16:9 scene as it sits in the vertical frame: drawn at this size, then trimmed to SHORT_W wide.
PIC_W, PIC_H = 864, 486
PIC_TOP = (SHORT_H - PIC_H) // 2 - 40
MIN_SECONDS, MAX_SECONDS = 20.0, 58.0
TARGET_SECONDS = 45.0
STALE_AFTER = timedelta(minutes=30)
FONT_DIRS = ("/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu")
CTA_TEXT = "▶ Video lengkapnya ada di channel ini"

_SENTENCE = re.compile(r"[^.!?…]+(?:[.!?…]+[\"'”’)]*|$)")


# ------------------------------------------------------------------ timing helpers
def sentence_timeline(sections: list[dict[str, str]], duration: float) -> list[dict[str, Any]]:
    """Every narration sentence with its estimated start and end (narration time follows text length)."""
    total = sum(len(s["narration"]) for s in sections) or 1
    sentences: list[dict[str, Any]] = []
    offset = 0
    for index, section in enumerate(sections):
        text = section["narration"]
        for match in _SENTENCE.finditer(text):
            piece = " ".join(match.group(0).split())
            if len(piece.strip(" .!?…\"'”’")) < 2:
                continue
            sentences.append({
                "section": index,
                "text": piece,
                "start": duration * (offset + match.start()) / total,
                "end": duration * (offset + match.end()) / total,
            })
        offset += len(text)
    return sentences


def parse_pauses(ffmpeg_log: str) -> list[tuple[float, float]]:
    """(start, end) of each silence that ffmpeg's silencedetect reported."""
    pauses: list[tuple[float, float]] = []
    start: float | None = None
    for line in ffmpeg_log.splitlines():
        found = re.search(r"silence_start: (-?[\d.]+)", line)
        if found:
            start = max(0.0, float(found.group(1)))
            continue
        found = re.search(r"silence_end: ([\d.]+)", line)
        if found and start is not None:
            pauses.append((start, float(found.group(1))))
            start = None
    return pauses


def snap_to_pause(
    moment: float,
    pauses: list[tuple[float, float]],
    *,
    is_start: bool,
    reach: float = 3.5,
    sentence_pause: float = 0.55,
) -> float:
    """Move a cut into the nearest pause between sentences so no word is clipped.

    The narrator breathes about 0.6-1.3 s between sentences and 0.3-0.5 s at commas, so only the
    longer pauses count. Unchanged when none is near; the narration's very start stays at 0.
    """
    if is_start and moment < 0.5:
        return 0.0
    best: tuple[float, float] | None = None
    for pause in pauses:
        if pause[1] - pause[0] < sentence_pause:
            continue
        distance = abs((pause[0] + pause[1]) / 2 - moment)
        if distance <= reach and (best is None or distance < abs((best[0] + best[1]) / 2 - moment)):
            best = pause
    if best is None:
        return moment
    if is_start:  # begin just before the voice comes back
        return max(best[0], best[1] - 0.12)
    return min(best[1], best[0] + 0.25)  # end just after the voice stops


def caption_chunks(text: str, max_chars: int = 26) -> list[str]:
    """Split a sentence into the short lines Shorts captions use."""
    chunks: list[str] = []
    current: list[str] = []
    for word in text.split():
        if current and len(" ".join(current + [word])) > max_chars:
            chunks.append(" ".join(current))
            current = []
        current.append(word)
    if current:
        chunks.append(" ".join(current))
    return chunks


def _ass_time(seconds: float) -> str:
    centis = int(round(max(0.0, seconds) * 100))
    return f"{centis // 360000}:{centis // 6000 % 60:02d}:{centis // 100 % 60:02d}.{centis % 100:02d}"


def _ass_text(text: str) -> str:
    return text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", " ")


def build_ass(hook: str, sentences: list[dict[str, Any]], length: float) -> str:
    """Subtitles for one Short: the hook on top, then the call to see the full video; captions below."""
    first, last = sentences[0]["start"], sentences[-1]["end"]
    scale = length / max(last - first, 0.1)
    cta_from = max(length - 3.0, length * 0.8)
    events = [
        f"Dialogue: 0,{_ass_time(0)},{_ass_time(cta_from)},Hook,,0,0,0,,{_ass_text(hook)}",
        f"Dialogue: 0,{_ass_time(cta_from)},{_ass_time(length)},Hook,,0,0,0,,{_ass_text(CTA_TEXT)}",
    ]
    for sentence in sentences:
        start, end = (sentence["start"] - first) * scale, (sentence["end"] - first) * scale
        chunks = caption_chunks(sentence["text"])
        total = sum(len(c) for c in chunks) or 1
        cursor = start
        for chunk in chunks:
            stop = cursor + (end - start) * len(chunk) / total
            events.append(
                f"Dialogue: 1,{_ass_time(cursor)},{_ass_time(min(stop, length))},Caption,,0,0,0,,{_ass_text(chunk)}"
            )
            cursor = stop
    caption_margin = SHORT_H - PIC_TOP - PIC_H - 190
    return "\n".join([
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {SHORT_W}",
        f"PlayResY: {SHORT_H}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
        "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding",
        "Style: Hook,DejaVu Sans,50,&H004AD5FF,&H000000FF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,4,2,8,"
        f"44,44,{max(60, PIC_TOP - 190)},1",
        "Style: Caption,DejaVu Sans,46,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,4,2,2,"
        f"44,44,{max(60, caption_margin)},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        *events,
        "",
    ])


def scene_portions(
    scenes: list[dict[str, Any]],
    start: float,
    end: float,
    min_seconds: float = 1.0,
    opening_seconds: float = 3.0,
) -> list[tuple[Path, float, Path | None]]:
    """The scenes under [start, end] as (picture, seconds, clip): a clip plays when its scene's end is in.

    A scene that would only flash by at the very start (under `opening_seconds`) is skipped: the next
    picture opens the Short, so its first seconds carry no fade between scenes.
    """
    portions: list[list[Any]] = []
    for scene in scenes:
        begin, finish = max(start, scene["start"]), min(end, scene["end"])
        if finish - begin <= 0.01:
            continue
        clip = scene["clip"] if finish >= scene["end"] - 0.05 else None
        portions.append([scene["picture"], finish - begin, clip])
    merged: list[list[Any]] = []
    for portion in portions:  # a sliver of a scene is not worth a cut: give it to its neighbour
        if merged and portion[1] < min_seconds:
            merged[-1][1] += portion[1]
        elif merged and merged[-1][1] < min_seconds:
            portion[1] += merged[-1][1]
            merged[-1] = portion
        else:
            merged.append(portion)
    if len(merged) > 1 and merged[0][1] < opening_seconds:
        merged[1][1] += merged[0][1]
        merged.pop(0)
    return [(p[0], p[1], p[2]) for p in merged]


# ------------------------------------------------------------------------ service
class ShortsService:
    def __init__(self, db: Session):
        self.db = db
        self.factory = ContentFactory(db)

    def list(self, project: ContentProject) -> list[dict[str, Any]]:
        rows = self.db.scalars(
            select(ContentAsset)
            .where(ContentAsset.project_id == project.id, ContentAsset.asset_type == "short")
            .order_by(ContentAsset.created_at, ContentAsset.name)
        )
        return [self._out(asset) for asset in rows]

    @staticmethod
    def _out(asset: ContentAsset) -> dict[str, Any]:
        meta = asset.meta or {}
        return {
            "id": str(asset.id),
            "status": asset.status,
            "url": asset.storage_url or None,
            "title": meta.get("title", ""),
            "hook": meta.get("hook", ""),
            "description": meta.get("description", ""),
            "start": meta.get("start"),
            "seconds": meta.get("seconds"),
            "picked_by": meta.get("picked_by"),
            "error": meta.get("error"),
            "created_at": asset.created_at.isoformat() if asset.created_at else None,
        }

    def start(self, business: Business, project: ContentProject, count: int = 3) -> list[dict[str, Any]]:
        video = self.db.scalar(
            select(ContentAsset.id).where(ContentAsset.project_id == project.id, ContentAsset.asset_type == "video")
        )
        if not video:
            raise ValidationError("Buat video panjangnya dulu: Shorts dipotong dari video yang sudah jadi.")
        now = datetime.now(timezone.utc)
        existing = list(
            self.db.scalars(
                select(ContentAsset).where(ContentAsset.project_id == project.id, ContentAsset.asset_type == "short")
            )
        )
        for asset in existing:
            created = asset.created_at if asset.created_at.tzinfo else asset.created_at.replace(tzinfo=timezone.utc)
            if asset.status == "rendering" and now - created < STALE_AFTER:
                raise ValidationError("Shorts proyek ini sedang dibuat. Tunggu sampai selesai.")
        layout = self.factory.scene_layout(project)
        sentences = sentence_timeline(layout["sections"], layout["duration"])
        if not sentences or layout["duration"] < MIN_SECONDS:
            raise ValidationError("Narasinya terlalu pendek untuk dipotong jadi Shorts.")
        picks, picked_by = self._pick(business, project, layout, sentences, count)
        self._remove(existing)  # a new set replaces the old one (free to make again)
        link = self._full_video_link(project)
        created_assets = []
        for number, pick in enumerate(picks, start=1):
            first, last = pick["first"], pick["last"]
            asset = ContentAsset(
                project_id=project.id,
                business_id=business.id,
                asset_type="short",
                name=f"Short {number}: {pick['title']}"[:300],
                storage_url="",
                mime_type="video/mp4",
                status="rendering",
                meta={
                    "number": number,
                    "title": pick["title"],
                    "hook": pick["hook"],
                    "description": self._description(project, pick, link),
                    "first_sentence": first,
                    "last_sentence": last,
                    "start": round(sentences[first]["start"], 2),
                    "seconds": round(sentences[last]["end"] - sentences[first]["start"], 1),
                    "picked_by": picked_by,
                    "aspect_ratio": "9:16",
                },
            )
            self.db.add(asset)
            created_assets.append(asset)
        self.db.commit()
        queue_shorts(self.db, project.id)
        return self.list(project)

    # ------------------------------------------------------------- picking
    def _pick(
        self, business: Business, project: ContentProject, layout: dict, sentences: list[dict], count: int
    ) -> tuple[list[dict[str, Any]], str]:
        picks: list[dict[str, Any]] = []
        picked_by = "auto"
        planners = [p for p in self.factory._visual_planners() if p]  # free planner only, never a paid model
        listing = "\n".join(
            f"[{i}] ({s['end'] - s['start']:.0f} dtk) {s['text'][:400]}" for i, s in enumerate(sentences)
        )
        prompt = (
            f"Judul video: {project.title}\n"
            f"Pilih {count} potongan terbaik untuk YouTube Shorts dari narasi video dokumenter di bawah. "
            f"Tiap potongan berupa kalimat berurutan dengan total {int(MIN_SECONDS) + 10}-{int(MAX_SECONDS) - 5} detik "
            "(jumlahkan perkiraan detik di tiap kalimat), dibuka kalimat yang langsung memikat (fakta mengejutkan "
            "atau pertanyaan), selesai di pikiran yang tuntas, bisa dipahami tanpa menonton video penuh, dan tidak "
            "saling tumpang tindih. Jangan pilih ajakan subscribe atau penutup.\n"
            'Balas JSON saja: {"shorts": [{"start": nomor kalimat pertama, "end": nomor kalimat terakhir, '
            '"title": "judul Shorts berbahasa Indonesia, maksimal 70 karakter, memikat tapi jujur", '
            '"hook": "teks di layar, maksimal 40 karakter", '
            '"description": "1-2 kalimat deskripsi berbahasa Indonesia", '
            '"hashtags": ["maksimal 3 tagar tanpa spasi"]}]}\n\n'
            f"NARASI (nomor, perkiraan detik, kalimat):\n{listing[:24000]}"
        )
        for planner in planners:
            try:
                result, _ = self.factory._run_llm(
                    business=business,
                    role_key="copywriter",
                    system="You are the editor of a faceless documentary YouTube channel. Reply with JSON only.",
                    prompt=prompt,
                    task_type="shorts_planning",
                    max_tokens=2000,
                    **planner,
                )
                data = result.try_json()
                entries = data.get("shorts") if isinstance(data, dict) else None
                for entry in entries if isinstance(entries, list) else []:
                    pick = self._clean_pick(entry, sentences, picks, project)
                    if pick:
                        picks.append(pick)
                break
            except ProviderBusyError:
                continue
            except (ProviderNotConfiguredError, AppError):
                log.exception("Shorts planner failed; picking by scene")
                break
        if len(picks) < count:
            picked_by = "auto" if not picks else "planner+auto"
            for pick in self._fallback_picks(layout, sentences, count, project):
                if len(picks) >= count:
                    break
                if not any(self._overlaps(pick, other) for other in picks):
                    picks.append(pick)
        else:
            picked_by = "planner"
        if not picks:
            raise ValidationError("Tidak ada bagian narasi yang cocok dipotong jadi Shorts.")
        picks = picks[:count]
        picks.sort(key=lambda p: p["first"])
        return picks, picked_by

    @staticmethod
    def _overlaps(a: dict, b: dict) -> bool:
        return not (a["last"] < b["first"] or b["last"] < a["first"])

    @staticmethod
    def _fit(first: int, last: int, sentences: list[dict]) -> tuple[int, int]:
        """Trim or extend a run of sentences to fit a Short's length."""
        def span(a: int, b: int) -> float:
            return sentences[b]["end"] - sentences[a]["start"]

        while last > first and span(first, last) > MAX_SECONDS:
            last -= 1
        while last + 1 < len(sentences) and span(first, last + 1) <= MAX_SECONDS and span(first, last) < MIN_SECONDS:
            last += 1
        return first, last

    def _clean_pick(self, entry: Any, sentences: list[dict], taken: list[dict], project: ContentProject) -> dict | None:
        if not isinstance(entry, dict):
            return None
        try:
            first, last = int(entry.get("start")), int(entry.get("end"))
        except (TypeError, ValueError):
            return None
        if not (0 <= first < len(sentences)) or last < first:
            return None
        first, last = self._fit(first, min(last, len(sentences) - 1), sentences)
        if sentences[last]["end"] - sentences[first]["start"] < MIN_SECONDS - 5 or sentences[last]["end"] - sentences[first]["start"] > MAX_SECONDS:
            return None
        pick = {
            "first": first,
            "last": last,
            "title": str(entry.get("title") or project.title).strip()[:90],
            "hook": str(entry.get("hook") or entry.get("title") or "").strip()[:60],
            "summary": str(entry.get("description") or "").strip()[:500],
            "hashtags": [
                "#" + re.sub(r"[^\w]", "", str(tag)) for tag in (entry.get("hashtags") or [])[:3]
                if re.sub(r"[^\w]", "", str(tag))
            ],
        }
        if any(self._overlaps(pick, other) for other in taken):
            return None
        return pick

    def _fallback_picks(self, layout: dict, sentences: list[dict], count: int, project: ContentProject) -> list[dict]:
        """Without the planner: sections with animated scenes first, each from its first sentence."""
        clips = self.factory._scene_assets(project, "clip")
        animated = {int(key.split(":")[1]) for key in clips if key.count(":") == 2}
        sections = layout["sections"]
        last_section = len(sections) - 1
        order = sorted(
            range(len(sections)),
            key=lambda i: (i not in animated, i == last_section, i),  # the closing call to action goes last
        )
        picks: list[dict] = []
        for section in order:
            first = next((n for n, s in enumerate(sentences) if s["section"] == section), None)
            if first is None:
                continue
            last = first
            while last + 1 < len(sentences) and sentences[last + 1]["end"] - sentences[first]["start"] <= TARGET_SECONDS:
                last += 1
            first, last = self._fit(first, last, sentences)
            title = re.sub(r"^\d+[.)]\s*", "", sections[section]["title"] or "")
            if not title or title.lower() == "pembuka":  # the opening has no title of its own
                title = project.title
            pick = {"first": first, "last": last, "title": title[:90], "hook": title[:60], "summary": "", "hashtags": []}
            if not any(self._overlaps(pick, other) for other in picks):
                picks.append(pick)
            if len(picks) >= count:
                break
        return picks

    def _full_video_link(self, project: ContentProject) -> str | None:
        from app.models.youtube import YouTubeVideo

        video_id = self.db.scalar(
            select(YouTubeVideo.video_id)
            .where(YouTubeVideo.content_project_id == project.id)
            .order_by(YouTubeVideo.created_at.desc())
        )
        return f"https://www.youtube.com/watch?v={video_id}" if video_id else None

    @staticmethod
    def _description(project: ContentProject, pick: dict, link: str | None) -> str:
        parts = [pick.get("summary") or pick["title"]]
        parts.append(f"Video lengkapnya: {link}" if link else f"Video lengkapnya ada di channel ini: \"{project.title}\".")
        tags = ["#shorts", *[t for t in pick.get("hashtags") or [] if t.lower() != "#shorts"]]
        parts.append(" ".join(tags))
        return "\n\n".join(parts)

    def _remove(self, assets: list[ContentAsset]) -> None:
        for asset in assets:
            if asset.storage_url:
                self._drop_file(asset.storage_url)
            self.db.delete(asset)
        self.db.flush()

    def _drop_file(self, url: str) -> None:
        path = _local_path_from_url(get_storage(), url)
        for media_file in self.db.scalars(select(MediaFile).where(MediaFile.path == str(path))):
            self.db.delete(media_file)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass

    def rerender(self, project: ContentProject) -> int:
        """Render the same moments again (after a layout change), keeping titles and descriptions."""
        rows = list(
            self.db.scalars(
                select(ContentAsset).where(ContentAsset.project_id == project.id, ContentAsset.asset_type == "short")
            )
        )
        for asset in rows:
            asset.status = "rendering"
            self.db.add(asset)
        self.db.commit()
        return self.render_pending(project.id)

    # ----------------------------------------------------------- rendering
    def render_pending(self, project_id: uuid.UUID) -> int:
        """Render every Short of the project still waiting; each failure is kept on its own Short."""
        project = self.db.get(ContentProject, project_id)
        if not project:
            return 0
        waiting = list(
            self.db.scalars(
                select(ContentAsset)
                .where(
                    ContentAsset.project_id == project.id,
                    ContentAsset.asset_type == "short",
                    ContentAsset.status == "rendering",
                )
                .order_by(ContentAsset.name)
            )
        )
        if not waiting:
            return 0
        try:
            layout = self.factory.scene_layout(project)
            sentences = sentence_timeline(layout["sections"], layout["duration"])
            scenes = self._scene_timeline(project, layout)
            pauses = self._pauses(layout["audio_path"])
        except Exception as exc:  # noqa: BLE001 - surface the reason on every Short
            for asset in waiting:
                self._failed(asset, exc)
            return 0
        done = 0
        for asset in waiting:
            try:
                self._render_one(project, asset, layout, sentences, scenes, pauses)
                done += 1
            except Exception as exc:  # noqa: BLE001
                log.exception("Short %s failed", asset.id)
                self._failed(asset, exc)
        return done

    def _failed(self, asset: ContentAsset, exc: Exception) -> None:
        asset.status = "failed"
        asset.meta = {**(asset.meta or {}), "error": str(exc)[:500] or exc.__class__.__name__}
        self.db.add(asset)
        self.db.commit()

    def _scene_timeline(self, project: ContentProject, layout: dict) -> list[dict[str, Any]]:
        storage = get_storage()
        pictures = self.factory._scene_assets(project, "image")
        clips = self.factory._scene_assets(project, "clip")
        timings = allocate_scene_seconds(layout["sections"], layout["duration"], layout["counts"])
        scenes, cursor = [], 0.0
        for key_row, seconds_row in zip(layout["keys"], timings):
            for key, seconds in zip(key_row, seconds_row):
                if key not in pictures:
                    raise ValidationError("Sebagian gambar adegan belum ada. Render ulang video panjangnya dulu.")
                scenes.append({
                    "start": cursor,
                    "end": cursor + seconds,
                    "picture": _local_path_from_url(storage, pictures[key].storage_url),
                    "clip": _local_path_from_url(storage, clips[key].storage_url) if key in clips else None,
                })
                cursor += seconds
        return scenes

    @staticmethod
    def _pauses(audio_path: Path) -> list[tuple[float, float]]:
        command = [
            settings.ffmpeg_binary, "-hide_banner", "-nostats", "-i", str(audio_path),
            "-af", "silencedetect=noise=-35dB:d=0.25", "-f", "null", "-",
        ]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=300)
        except subprocess.SubprocessError:
            return []
        return parse_pauses(result.stderr)

    def _render_one(
        self,
        project: ContentProject,
        asset: ContentAsset,
        layout: dict,
        sentences: list[dict],
        scenes: list[dict],
        pauses: list[tuple[float, float]],
    ) -> None:
        meta = asset.meta or {}
        first = min(int(meta["first_sentence"]), len(sentences) - 1)
        last = min(max(int(meta["last_sentence"]), first), len(sentences) - 1)
        chosen = sentences[first : last + 1]
        start = snap_to_pause(chosen[0]["start"], pauses, is_start=True)
        end = snap_to_pause(chosen[-1]["end"], pauses, is_start=False)
        end = min(end, layout["duration"], start + MAX_SECONDS + 1.5)
        if end - start < 3:
            raise ValidationError("Potongan narasinya terlalu pendek.")
        length = end - start
        media = MediaService(self.db)
        output = Path(tempfile.gettempdir()) / f"karyawan-{uuid.uuid4().hex[:8]}-short-{meta.get('number', 1)}.mp4"
        with tempfile.TemporaryDirectory(prefix="karyawan-short-") as tmp:
            folder = Path(tmp)
            portions = scene_portions(scenes, start, end)
            parts = media.render_scene_clips(portions, folder, width=PIC_W, height=PIC_H)
            listing = folder / "parts.txt"
            listing.write_text("\n".join(f"file '{part.as_posix()}'" for part in parts), encoding="utf-8")
            picture = folder / "picture.mp4"
            media._run_ffmpeg(
                [settings.ffmpeg_binary, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                 "-i", str(listing), "-c", "copy", str(picture)],
                picture,
                timeout=600,
            )
            subtitles = folder / "captions.ass"
            subtitles.write_text(build_ass(meta.get("hook") or project.title, chosen, length), encoding="utf-8")
            media._run_ffmpeg(
                self.compose_command(picture, layout["audio_path"], subtitles, start, length, output),
                output,
                timeout=900,
            )
        if asset.storage_url:  # made again: the new file replaces the old one
            self._drop_file(asset.storage_url)
        url, path = media.persist_render(output, subdir="shorts")
        asset.storage_url = url
        asset.status = "ready"
        asset.meta = {**meta, "start": round(start, 2), "seconds": round(length, 1), "error": None}
        self.db.add(asset)
        self.db.add(
            MediaFile(
                business_id=asset.business_id,
                project_id=project.id,
                filename=path.name,
                path=str(path),
                mime_type="video/mp4",
                size_bytes=path.stat().st_size,
                source="generated",
                license_note="Cut from the project's own story video (AI illustrations and narration).",
            )
        )
        self.db.commit()

    @staticmethod
    def compose_command(
        picture: Path, audio: Path, subtitles: Path, start: float, length: float, output: Path
    ) -> list[str]:
        """The 16:9 scenes in a 9:16 frame over a blurred copy, captions burned in, the narration cut."""
        escaped = subtitles.as_posix().replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        fonts = next((d for d in FONT_DIRS if Path(d).is_dir()), None)
        subtitle_filter = f"subtitles=filename='{escaped}'" + (f":fontsdir='{fonts}'" if fonts else "")
        fade_out = max(0.0, length - 0.4)
        graph = (
            f"[0:v]split=2[back][front];"
            f"[back]scale={SHORT_W}:{SHORT_H}:force_original_aspect_ratio=increase,crop={SHORT_W}:{SHORT_H},"
            f"gblur=sigma=18,eq=brightness=-0.12[blurred];"
            f"[front]crop={SHORT_W}:{PIC_H}[picture];"
            f"[blurred][picture]overlay=0:{PIC_TOP},{subtitle_filter},format=yuv420p[video];"
            f"[1:a]afade=t=in:d=0.15,afade=t=out:st={fade_out:.2f}:d=0.4[voice]"
        )
        return [
            settings.ffmpeg_binary, "-y", "-loglevel", "error",
            "-i", str(picture),
            "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", str(audio),
            "-filter_complex", graph, "-map", "[video]", "-map", "[voice]",
            "-t", f"{length:.3f}", "-r", "25",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-threads", "2",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(output),
        ]


def queue_shorts(db: Session, project_id: uuid.UUID) -> None:
    """Render on the worker (a few minutes); inline when there is no queue."""
    if settings.celery_task_always_eager:
        ShortsService(db).render_pending(project_id)
        return
    from app.workers.tasks import render_shorts

    try:
        render_shorts.delay(str(project_id))
    except Exception:
        log.exception("Could not queue the Shorts; rendering inline")
        ShortsService(db).render_pending(project_id)
