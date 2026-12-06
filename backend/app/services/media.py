from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ExternalServiceError, MediaToolNotConfiguredError, ProviderNotConfiguredError
from app.models.ai import AIUsageLog
from app.services.ai import resolve_api_key
from app.services.budget import BudgetService
from app.services.storage import get_storage


def ffmpeg_available() -> bool:
    return shutil.which(settings.ffmpeg_binary) is not None


def ffprobe_available() -> bool:
    return shutil.which("ffprobe") is not None


TTS_MAX_CHARS = 4000  # OpenAI /audio/speech rejects inputs above 4096 characters.


def split_for_tts(text: str, limit: int = TTS_MAX_CHARS) -> list[str]:
    """Split narration into request-sized chunks on paragraph/sentence boundaries."""
    sentences: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text.strip()):
        paragraph = " ".join(paragraph.split())
        if paragraph:
            sentences.extend(s for s in re.split(r"(?<=[.!?])\s+", paragraph) if s)
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        while len(sentence) > limit:  # pathological sentence: hard split on a space
            cut = sentence.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            if current:
                chunks.append(current)
                current = ""
            chunks.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        candidate = f"{current} {sentence}".strip()
        if len(candidate) > limit:
            chunks.append(current)
            current = sentence
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def join_mp3_parts(parts: list[bytes]) -> bytes:
    """Losslessly concatenate MP3 parts with FFmpeg's concat demuxer."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        listing = folder / "parts.txt"
        lines = []
        for index, data in enumerate(parts):
            part = folder / f"part{index:03d}.mp3"
            part.write_bytes(data)
            lines.append(f"file '{part.as_posix()}'")
        listing.write_text("\n".join(lines), encoding="utf-8")
        output = folder / "joined.mp3"
        result = subprocess.run(
            [settings.ffmpeg_binary, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
             "-i", str(listing), "-c", "copy", str(output)],
            capture_output=True,
            timeout=300,
        )
        if result.returncode != 0 or not output.exists():
            raise ExternalServiceError(f"Joining narration parts failed: {result.stderr.decode()[:300]}")
        return output.read_bytes()


def probe_duration_seconds(path: Path) -> float | None:
    if not ffprobe_available():
        return None
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        return float(result.stdout.strip())
    except (ValueError, subprocess.SubprocessError):
        return None


class MediaService:
    def __init__(self, db: Session):
        self.db = db
        self.storage = get_storage()

    # ------------------------------------------------------------------ images
    def generate_image(
        self,
        prompt: str,
        *,
        business_id: uuid.UUID,
        aspect_ratio: str = "16:9",
        filename_prefix: str = "image",
    ) -> tuple[str, Path]:
        provider = settings.image_provider.lower()
        if provider != "openai":
            raise ProviderNotConfiguredError(
                f"Image provider '{provider or 'unset'}' is not implemented/configured.",
                details={"status": "awaiting_credentials"},
            )
        api_key = resolve_api_key(self.db, "openai")
        if not api_key:
            raise ProviderNotConfiguredError(
                "OpenAI is not configured; image generation is unavailable.",
                details={"status": "awaiting_credentials"},
            )
        size = {"16:9": "1536x1024", "9:16": "1024x1536", "1:1": "1024x1024"}.get(aspect_ratio, "1024x1024")
        estimated = Decimal("0.06")
        budget = BudgetService(self.db)
        budget.check_can_spend(business_id, estimated)
        started = datetime.now(timezone.utc)
        try:
            with httpx.Client(timeout=180) as client:
                response = client.post(
                    f"{settings.openai_base_url.rstrip('/')}/images/generations",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={"model": settings.image_model, "prompt": prompt, "size": size, "n": 1},
                )
            if response.status_code >= 400:
                raise ExternalServiceError(
                    f"Image generation failed ({response.status_code}): {response.text[:400]}"
                )
            data = response.json()["data"][0]
            if data.get("b64_json"):
                image_bytes = base64.b64decode(data["b64_json"])
            elif data.get("url"):
                with httpx.Client(timeout=180) as client:
                    image_bytes = client.get(data["url"]).content
            else:
                raise ExternalServiceError("Image provider returned no image payload")
        except httpx.HTTPError as exc:
            raise ExternalServiceError(f"Image generation request failed: {exc}") from exc

        url, path = self.storage.save_bytes(image_bytes, f"{filename_prefix}.png", subdir="images")
        budget.record_ai_spend(business_id, estimated, reason="image_generation")
        self.db.add(
            AIUsageLog(
                business_id=business_id,
                provider="openai",
                model=settings.image_model,
                request_type="image_generation",
                cost_usd=estimated,
                latency_ms=int((datetime.now(timezone.utc) - started).total_seconds() * 1000),
                status="success",
                created_at=datetime.now(timezone.utc),
            )
        )
        self.db.commit()
        return url, path

    # --------------------------------------------------------------------- tts
    def synthesize_speech(
        self,
        text: str,
        *,
        business_id: uuid.UUID,
        voice: str | None = None,
        filename_prefix: str = "narration",
    ) -> tuple[str, Path]:
        provider = settings.tts_provider.lower()
        if provider != "openai":
            raise ProviderNotConfiguredError(
                f"TTS provider '{provider or 'unset'}' is not implemented/configured.",
                details={"status": "awaiting_credentials"},
            )
        api_key = resolve_api_key(self.db, "openai")
        if not api_key:
            raise ProviderNotConfiguredError(
                "OpenAI is not configured; voice generation is unavailable.",
                details={"status": "awaiting_credentials"},
            )
        chunks = split_for_tts(text)
        if not chunks:
            raise ExternalServiceError("Voice generation needs non-empty narration text.")
        if len(chunks) > 1 and not ffmpeg_available():
            raise MediaToolNotConfiguredError(
                "Narration is longer than one TTS request; FFmpeg is required to join the parts.",
                details={"status": "not_configured", "parts": len(chunks)},
            )
        estimated = (Decimal(sum(len(c) for c in chunks)) * Decimal("0.000015")).quantize(Decimal("0.000001"))
        if estimated <= 0:
            estimated = Decimal("0.000001")
        budget = BudgetService(self.db)
        # Check the whole narration up front so a budget stop never leaves half-paid audio behind.
        budget.check_can_spend(business_id, estimated)

        payload_base = {"model": settings.tts_model, "voice": voice or settings.tts_voice}
        if settings.tts_instructions.strip() and "gpt-4o" in settings.tts_model:
            payload_base["instructions"] = settings.tts_instructions.strip()
        parts: list[bytes] = []
        try:
            with httpx.Client(timeout=240) as client:
                for chunk in chunks:
                    response = client.post(
                        f"{settings.openai_base_url.rstrip('/')}/audio/speech",
                        headers={"Authorization": f"Bearer {api_key}"},
                        json={**payload_base, "input": chunk},
                    )
                    if response.status_code >= 400:
                        raise ExternalServiceError(
                            f"Voice generation failed ({response.status_code}): {response.text[:400]}"
                        )
                    parts.append(response.content)
        except httpx.HTTPError as exc:
            raise ExternalServiceError(f"Voice generation request failed: {exc}") from exc
        finally:
            # Charge for what was actually synthesized, even if a later part failed.
            done_chars = sum(len(c) for c in chunks[: len(parts)])
            if done_chars:
                spent = (Decimal(done_chars) * Decimal("0.000015")).quantize(Decimal("0.000001"))
                budget.record_ai_spend(business_id, spent, reason="voice_generation")
                self.db.add(
                    AIUsageLog(
                        business_id=business_id,
                        provider="openai",
                        model=settings.tts_model,
                        request_type="tts",
                        cost_usd=spent,
                        status="success" if len(parts) == len(chunks) else "partial",
                        created_at=datetime.now(timezone.utc),
                    )
                )
                self.db.commit()

        audio = parts[0] if len(parts) == 1 else join_mp3_parts(parts)
        return self.storage.save_bytes(audio, f"{filename_prefix}.mp3", subdir="audio")

    # ---------------------------------------------------------------- subtitles
    @staticmethod
    def build_srt(narration: str, duration_seconds: float, dest: Path) -> Path:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", narration) if s.strip()]
        if not sentences:
            sentences = [narration.strip()[:200]] if narration.strip() else ["."]
        total_chars = sum(len(s) for s in sentences) or 1
        cursor = 0.0
        lines: list[str] = []
        for index, sentence in enumerate(sentences, start=1):
            share = max(duration_seconds * (len(sentence) / total_chars), 0.6)
            start, end = cursor, cursor + share
            cursor = end
            lines.append(
                f"{index}\n{_srt_ts(start)} --> {_srt_ts(min(end, duration_seconds) if duration_seconds else end)}\n{sentence}\n"
            )
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text("\n".join(lines), encoding="utf-8")
        return dest

    # ------------------------------------------------------------------- video
    def assemble_video(
        self,
        *,
        image_path: Path,
        audio_path: Path,
        aspect_ratio: str = "16:9",
        subtitle_path: Path | None = None,
        output_name: str = "render.mp4",
    ) -> Path:
        if not ffmpeg_available():
            raise MediaToolNotConfiguredError(
                "FFmpeg is not installed on this machine. Install FFmpeg and set FFMPEG_BINARY to enable rendering.",
                details={"status": "media_tool_missing", "binary": settings.ffmpeg_binary},
            )
        width, height = (1920, 1080) if aspect_ratio != "9:16" else (1080, 1920)
        output = Path(tempfile.gettempdir()) / f"karyawan-{uuid.uuid4().hex[:8]}-{output_name}"
        vf = (
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black"
        )
        if subtitle_path and subtitle_path.exists():
            escaped = str(subtitle_path).replace("\\", "/").replace(":", "\\:")
            vf += f",subtitles='{escaped}'"
        command = [
            settings.ffmpeg_binary,
            "-y",
            "-loop",
            "1",
            "-i",
            str(image_path),
            "-i",
            str(audio_path),
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-tune",
            "stillimage",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-pix_fmt",
            "yuv420p",
            "-shortest",
            str(output),
        ]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=900)
        except subprocess.SubprocessError as exc:
            raise MediaToolNotConfiguredError(f"FFmpeg execution failed: {exc}") from exc
        if result.returncode != 0:
            raise ExternalServiceError(f"FFmpeg failed: {result.stderr[-800:]}")
        return output

    def persist_render(self, render_path: Path, subdir: str = "videos") -> tuple[str, Path]:
        data = render_path.read_bytes()
        url, stored = self.storage.save_bytes(data, render_path.name, subdir=subdir)
        try:
            render_path.unlink(missing_ok=True)
        except OSError:
            pass
        return url, stored


def _srt_ts(seconds: float) -> str:
    milliseconds = int(round(seconds * 1000))
    hours, remainder = divmod(milliseconds, 3600000)
    minutes, remainder = divmod(remainder, 60000)
    secs, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def media_capabilities(db: Session) -> dict:
    ffmpeg_ok = ffmpeg_available()
    ffprobe_ok = ffprobe_available()
    public_base = settings.app_base_url.rstrip("/")
    notes: list[str] = []
    if not ffmpeg_ok:
        notes.append("FFmpeg is not installed; video assembly and audio muxing are unavailable.")
    if not ffprobe_ok:
        notes.append("FFprobe is not installed; media duration probing is unavailable.")
    if "localhost" in public_base or "127.0.0.1" in public_base:
        notes.append(
            "APP_BASE_URL points to localhost. Platforms that require remote media URLs "
            "(Meta, Instagram, Pinterest) will reject publishing until a public URL is configured."
        )
    return {
        "ffmpeg_available": ffmpeg_ok,
        "ffprobe_available": ffprobe_ok,
        "storage_dir": str(settings.media_dir),
        "public_media_base": public_base,
        "notes": notes,
        "ffmpeg": {
            "available": ffmpeg_ok,
            "status": "operational" if ffmpeg_ok else "not_installed",
        },
        "ffprobe": {
            "available": ffprobe_ok,
            "status": "operational" if ffprobe_ok else "not_installed",
        },
        "image_generation": {
            "provider": settings.image_provider,
            "model": settings.image_model,
            "configured": bool(settings.image_provider and resolve_api_key(db, settings.image_provider)),
        },
        "tts": {
            "provider": settings.tts_provider,
            "model": settings.tts_model,
            "configured": bool(settings.tts_provider and resolve_api_key(db, settings.tts_provider)),
        },
        "video_generation": {
            "provider": settings.video_provider,
            "configured": bool(settings.video_provider),
            "status": "not_configured" if not settings.video_provider else "awaiting_credentials",
        },
    }
