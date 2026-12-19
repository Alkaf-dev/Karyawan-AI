# Film Sirah Stage 2 (Assemble + Upload) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When the last clip of an approved episode is uploaded, assemble the clips with an AI narrator into one video and upload it to YouTube (public request, made for kids), with status, retry and Telegram notice.

**Architecture:** `film_video.py` (pure narration timing + FFmpeg command, and `FilmVideoEditor.assemble`) and `film_publish.py` (`FilmPublisher.publish`: description, YouTube upload, office events, notice) are run by one Celery task `karyawan.publish_film_episode`, queued from `FilmService.upload_clip` when the episode becomes `clips_complete`, or from a retry endpoint.

**Tech Stack:** FastAPI, SQLAlchemy/Alembic, Celery, FFmpeg (server only; not installed on the dev laptop), OpenAI TTS via `MediaService.synthesize_speech`, `YouTubeAdapter.upload_video`, Next.js.

**Spec:** `docs/superpowers/specs/2026-12-19-film-sirah-stage2-design.md`

## Global Constraints

- Episode `video_status` values: `none | assembling | uploading | published | failed`.
- Narration starts at shot `start_seconds + 0.3`; narration longer than 7.5 s is sped up with `atempo`, at most 1.3×.
- Output 1280×720, 30 fps, H.264 + AAC; FFmpeg via `MediaService._run_ffmpeg` (low priority).
- Upload: `privacy_status="public"`, `made_for_kids=True`, `category_id="27"`, `language="id"`, `contains_synthetic_media=True`, playlist "Film Sirah" (failure non-fatal).
- Title `Episode {number}: {title}`; never upload an episode that already has `youtube_video_id`.
- Office events for roles `voiceover_producer`, `video_editor`, `youtube_manager` when the agent resolves.
- User-facing text in Indonesian.

## Review Focus

- A shot whose clip has no audio track: assembly must still work (silent base for that clip).
- A shot without narration: no TTS call for it.
- An episode edited after publishing (status drops back, clips re-complete): no second upload; owner notified.
- No connected YouTube account: `failed` with a clear Indonesian message, no crash.
- YouTube returns `privacyStatus: private` (audit pending): stored as `youtube_privacy="private"` and mentioned in the notice.

---

### Task 1: Data, settings and adapter options

**Files:** Modify `backend/app/models/film.py`, `backend/app/core/config.py`, `backend/app/integrations/youtube.py`, `backend/app/services/media.py`; Create `backend/alembic/versions/b8e3f0a5c2d7_film_video.py`; Test `backend/tests/test_film_video.py`.

**Interfaces – Produces:** `FilmEpisode.video_status: str = "none"`, `video_error: str(1000)`, `video_url: str(500)`, `youtube_video_id: str(40)`, `youtube_privacy: str(20)`, `published_at: datetime|None`; `settings.film_narrator_voice: str = "onyx"`, `settings.film_narrator_instructions: str`; `YouTubeAdapter.upload_video(..., made_for_kids: bool = False)` sets `status.selfDeclaredMadeForKids`; `MediaService.synthesize_speech(..., instructions: str | None = None)` overrides `settings.tts_instructions`.

- [ ] Test `test_upload_video_marks_made_for_kids`: patch `httpx.Client` to capture init JSON; assert `status.selfDeclaredMadeForKids is True` when `made_for_kids=True`, False by default.
- [ ] Implement; migration adds the six columns (server defaults `none`/`""`).
- [ ] Run test file → PASS; commit.

### Task 2: Assembly

**Files:** Create `backend/app/services/film_video.py`; Test `backend/tests/test_film_video.py`.

**Interfaces – Produces:**
- `narration_cues(shots: list[FilmShot]) -> list[tuple[int, str, float]]` → (shot number, text, start seconds) for shots with narration, start = `start_seconds + 0.3`.
- `tempo_for(duration: float) -> float` → 1.0 if ≤ 7.5, else `min(duration / 7.5, 1.3)`.
- `assembly_command(clips: list[Path], has_audio: list[bool], cues: list[tuple[Path, float, float]], output: Path) -> list[str]` (cue = audio path, start s, tempo).
- `FilmVideoEditor(db).assemble(episode: FilmEpisode, on_step: Callable[[str], None] | None = None) -> tuple[str, Path]` → stored URL + path; raises `ValidationError` if any shot lacks an approved clip.

- [ ] Tests: `test_narration_cues_skip_empty_and_offset` (shots 1–3, narration only on 2 with start 8 → `[(2, "…", 8.3)]`); `test_tempo_caps_at_1_3` (7.0→1.0, 9.0→1.2, 20→1.3); `test_assembly_command_shape` (2 clips, second without audio, one cue: command contains `concat=n=2:v=1:a=1`, `anullsrc`, `adelay=8300|8300`, `atempo=1.2`, `sidechaincompress`, `scale=1280:720`, `fps=30`, `libx264`, ends with output path); `test_assemble_needs_every_clip` (episode with a shot lacking clip → ValidationError); `test_assemble_runs_tts_per_narrated_shot` (monkeypatch `MediaService.synthesize_speech` and `_run_ffmpeg`, `probe_duration_seconds`, `has_audio_stream`; assert TTS called once per narrated shot with `voice=settings.film_narrator_voice`).
- [ ] Implement: audio presence by `ffprobe -select_streams a`; clip audio volume normal, ducked by narration via `sidechaincompress=threshold=0.03:ratio=8`; narration mixed with `amix ... normalize=0`; timeout 1800 s.
- [ ] Run → PASS; commit.

### Task 3: Publishing

**Files:** Create `backend/app/services/film_publish.py`; Test `backend/tests/test_film_publish.py`.

**Interfaces – Consumes:** Task 1 columns, Task 2 `FilmVideoEditor`. **Produces:** `build_description(episode, series) -> str` (lesson, "Rujukan:" + one line per `refs` label, note "Naskah ditinjau ustadz. Gambar dan suara dibuat dengan bantuan AI."); `FilmPublisher(db).run(episode_id) -> FilmEpisode` doing assemble → upload, setting statuses, office events, `notify_owner`.

- [ ] Tests (adapter and editor faked): `test_publish_uploads_public_for_kids` (upload kwargs match Global Constraints; episode `published`, `youtube_video_id`, `youtube_privacy` from response; Telegram text contains the YouTube link); `test_private_lock_is_reported` (response privacy private → notice mentions "Private"); `test_no_youtube_account_fails_clearly`; `test_already_uploaded_is_not_uploaded_again`; `test_description_lists_refs`.
- [ ] Implement: account = connected `SocialAccount` with `platform_key="youtube"` for the business; failures set `failed` + message and re-raise retryable network errors as `ExternalServiceError`.
- [ ] Run → PASS; commit.

### Task 4: Trigger, task, API

**Files:** Modify `backend/app/workers/tasks.py`, `backend/app/services/film_service.py`, `backend/app/api/v1/films.py`; Test `backend/tests/test_film_publish.py`.

**Interfaces – Produces:** task `karyawan.publish_film_episode(episode_id)` (autoretry on `ExternalServiceError`, max 2, countdown 600); `FilmService.queue_publish(episode)`; `POST /films/episodes/{id}/publish` (manager; allowed when `clips_complete` and `video_status in {none, failed}`); `_episode_head` gains the video fields.

- [ ] Tests: `test_last_clip_queues_publish` (eager mode, publisher faked: uploading the 38th clip runs it once); `test_retry_endpoint_only_when_failed` (409/422 otherwise).
- [ ] Implement; run full backend suite → exit 0; commit.

### Task 5: Owner view

**Files:** Modify `frontend/src/lib/film-types.ts`, `frontend/src/components/film-flow-pack.tsx`.

- [ ] Show video status line in the Flow pack header: assembling "Karyawan sedang merakit video…", uploading "Sedang diunggah ke YouTube…", published link "Tonton di YouTube" (+ "(masih Private sampai audit YouTube disetujui)" when private), failed error + button "Rakit & unggah lagi" posting to the retry endpoint.
- [ ] `npx tsc --noEmit` = 0, eslint on changed files = 0; commit.
