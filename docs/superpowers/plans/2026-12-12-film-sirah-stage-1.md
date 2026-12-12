# Film Sirah — Tahap 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A free pipeline that plans one continuous story series (from Prophet Ibrahim to the passing of Prophet Muhammad ﷺ), turns each planned episode in order into an approved, scene-by-scene script for a 5-minute faceless 3D-animated children's film, draws each scene's start picture on the owner's laptop, and gives the owner a daily "Flow pack" page (copy prompt, download picture, upload clip) with Telegram reminders.

**Architecture:** New `film` models (series → characters, ordered plan items → episode → shots) hang off a `ContentProject` per episode, so pictures and clips reuse `ContentAsset`, storage and the existing laptop render queue (`LocalRenderJob`, new `style` column). The script is written by the existing free planner chain (`ContentFactory._visual_planners` + `_run_llm`, strict, no paid fallback) in two passes (outline, then shots per part), checked by a pure validator, and turned into Flow prompts by a pure template function. Telegram uses the Bot API over httpx with polling from Celery beat (no public webhook needed).

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, Celery beat, httpx, pytest (SQLite); Next.js (static-export compatible) + React Query; ComfyUI render agent (`tools/render-agent/render_agent.py`).

**Spec:** `docs/superpowers/specs/2026-12-10-film-sirah-flow-design.md` (Indonesian). Stage 1 = spec §5.1–5.6. Stage 2 (§5.7: assembly, watch-before-publish, YouTube, Shorts) is NOT in this plan.

## Global Constraints

- Free only: script text comes from `ContentFactory._visual_planners()` in order; never fall back to the agent's own (possibly paid) model or to OpenAI. If `_visual_planners()` returns `[{}]` (no planner configured), fail with `ValidationError("Model gratis (VISUAL_PLANNING_PROVIDER) belum diatur.")`.
- Every shot is exactly `SHOT_SECONDS = 8`. Shot count = `ceil(target_seconds / 8)`; default `target_seconds = 300` → **38 shots**.
- Dialogue ≤ `MAX_DIALOGUE_WORDS = 15` words; narration ≤ `MAX_NARRATION_WORDS = 18` words; both Indonesian. Flow prompt text is English.
- Nobody on screen has a face. No prophet (Muhammad ﷺ, Ibrahim, Ismail, Ishaq, …), no wife or close family of a prophet (incl. the Prophet's ﷺ wives, Ahlul Bait, Hajar, Sarah, Abdullah, Aminah) ever appears on screen or speaks (narration may mention them). War = first-person POV only, no blood.
- Frame story: every episode = 2 opening frame shots + story shots + 2 closing frame shots. Frame shots contain only `UMAR` and `KAKEK` (present-day simple Indonesian house, late afternoon); story shots never contain them.
- No music anywhere: every Flow prompt says `No music.`
- A script containing `[PERLU RUJUKAN]` anywhere cannot be approved.
- Source per plan item: `Al-Qur'an; Qashashul Anbiya (Ibnu Katsir)` for items before the Prophet's ﷺ birth, `Ar-Rahiq Al-Makhtum` from his birth on.
- Daily quota default `FILM_DAILY_CLIPS = 5`; reminders 07:00 WIB (`crontab(hour=0, minute=0)` UTC) and 16:00 WIB (`crontab(hour=9, minute=0)` UTC). "Today" means the WIB date (UTC+7).
- UI copy is Indonesian; code, identifiers and commit messages English (match repo style: `Content: ...` / `Film: ...` prefixes, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`).
- Frontend must work under `STATIC_EXPORT=1`: no new dynamic route segments; use `/films?episode=<id>` with `useSearchParams` inside `<Suspense>` (pattern: `frontend/src/app/(app)/settings/integrations/page.tsx`). Read `frontend/AGENTS.md` first.
- Tests run from `backend/`: `.venv/Scripts/pytest <file> -v`. LLM calls are faked by monkeypatching `ContentFactory._run_llm` (pattern: `backend/tests/test_local_render.py::_fakes`).

## Review Focus

1. **The free model returns the wrong number of shots, or lines over the word limits** → repaired up to 2 times, then the episode becomes `draft_failed` with a readable reason; no half-written shots remain. (Task 4 test `test_bad_shots_are_repaired_then_fail_cleanly`.)
2. **The free model is busy halfway (outline done, a shot pass hits `ProviderBusyError`)** → episode `draft_failed`, `error` carries the busy message ("…until…"), retry via `POST /films/episodes/{id}/regenerate` starts over cleanly. (Task 4 test `test_busy_model_marks_draft_failed_and_retry_starts_over`.)
3. **Laptop offline for days** → film picture jobs keep waiting (the watchdog must not fail them); the pack still shows the prompt with "gambar belum jadi". (Task 6 test `test_watchdog_leaves_film_jobs_waiting`.)
4. **Wrong clip uploaded (a PNG, an HTML error page, a 30-second video, a 120 MB file)** → 422 with an Indonesian reason; re-uploading a valid clip replaces the old one. (Task 7 test `test_clip_upload_rejects_wrong_files_and_replaces`.)
5. **Telegram not configured, chat not linked, or Telegram API down** → reminder tasks never raise; the in-app notification is still created. (Task 8 test `test_reminders_survive_missing_or_failing_telegram`.)

---

### Task 1: Film data model, migration, settings, series endpoints

**Files:**
- Create: `backend/app/models/film.py`
- Modify: `backend/app/models/__init__.py` (export new models), `backend/app/models/local_render.py` (add `style`), `backend/app/core/config.py` (new settings)
- Create: `backend/alembic/versions/f3c9a1d7e2b4_film_sirah.py` (down_revision `e5b8f2a7c3d1`)
- Create: `backend/app/services/film_service.py` (series part only in this task)
- Create: `backend/app/api/v1/films.py`; Modify: `backend/app/api/v1/router.py`
- Test: `backend/tests/test_film_flow.py`

**Interfaces:**
- Produces (models, all `UUIDPrimaryKeyMixin, Base`, timestamps `created_at` like `LocalRenderJob`):
  - `FilmSeries`: `business_id` FK businesses CASCADE, `title: str(300)`, `style: str(400)`, `rules_note: Text` (free text shown to the writer), `extra_forbidden: JSON list[str] = []` (names the owner adds to the on-screen ban), `plan_status: str(20)` in `{"none","drafting","draft_failed","needs_approval","approved"}`, `plan_error: str(1000)`.
  - `FilmPlanItem`: `series_id` FK CASCADE, `position: int` (1-based, unique per series), `title: str(300)`, `era: str(120)`, `summary: Text`, `key_events: JSON list[str]`, `source_book: str(300)`, `episode_id: uuid|None`.
  - `FilmCharacter`: `series_id` FK CASCADE, `key: str(40)` (upper snake, unique per series), `name: str(120)`, `kind: str(20)` in `{"frame","companion","ordinary"}`, `description: Text` (English, fixed, copied verbatim into prompts), `sheet_asset_id: uuid|None`.
  - `FilmEpisode`: `series_id` FK CASCADE, `business_id`, `project_id` FK content_projects CASCADE (one `ContentProject` per episode, `content_type="film_episode"`), `plan_item_id` FK film_plan_items, `number: int` (= plan position), `title: str(300)`, `lesson: str(500)`, `target_seconds: int = 300`, `status: str(30)` in `{"drafting","draft_failed","needs_approval","approved","clips_complete"}`, `error: str(1000)`, `approved_by_user_id: uuid|None`, `approved_at: datetime|None`.
  - `FilmShot`: `episode_id` FK CASCADE, `number: int` (1-based), `start_seconds: int`, `part_title: str(200)`, `location: str(500)`, `characters: JSON list[str]` (character keys), `start_frame: Text`, `camera: str(500)`, `actions: JSON list[{"from": int, "to": int, "text": str}]`, `dialogue: JSON {"speaker": key, "tone": str, "line": str} | None`, `narration: Text`, `ambience: str(500)`, `source_ref: str(300)`, `approval: str(20)` in `{"needs_approval","approved","rewrite_requested"}`, `owner_note: str(1000)`, `frame_asset_id: uuid|None`, `clip_asset_id: uuid|None`.
  - `FilmQuota`: `business_id`, `day: Date` (WIB), `shot_ids: JSON list[str]`; unique (business_id, day).
  - `TelegramLink`: `user_id` FK users CASCADE unique, `chat_id: str(40)|None`, `link_code: str(16)|None`, `code_expires_at`, `linked_at`.
  - `TelegramState`: single row, `update_offset: int = 0`.
  - `LocalRenderJob.style: str(20) = "anime"` (new column, server default `"anime"`).
- Produces (settings in `Settings`): `film_daily_clips: int = 5`, `telegram_bot_token: str = ""`, `telegram_bot_username: str = ""`.
- Produces (service): `FilmService(db).create_series(business: Business, title: str) -> FilmSeries` — creates the series with `DEFAULT_STYLE`, `plan_status="none"` and the two frame characters from `DEFAULT_FRAME_CHARACTERS` (constants in `film_service.py`, values below).
- Produces (API, prefix `/films`, auth like `render_agent.py::_project` with `require_business_access`): `POST /films/series {business_id, title}` (manager) → series JSON incl. characters; `GET /films/series?business_id=` (viewer) → list with episodes summary (`id, number, title, status, shots_total, clips_done`); `POST /films/series/{id}/characters {key, name, kind, description}` (manager).

Constants (exact):
```python
DEFAULT_STYLE = "3D animated feature film, soft warm lighting, rich textures"
DEFAULT_FRAME_CHARACTERS = [
    {"key": "UMAR", "name": "Umar", "kind": "frame",
     "description": "boy, about 10, slim, light brown skin, short black curly hair, light blue koko shirt, "
                    "dark trousers, white kopiah"},
    {"key": "KAKEK", "name": "Kakek", "kind": "frame",
     "description": "elderly grandfather, slightly stooped, short white beard outline, white koko shirt, "
                    "brown batik sarong, black peci, holds wooden prayer beads"},
]
FACELESS = "faceless: blank smooth face with no eyes, nose or mouth"
```
`FilmCharacter.description` is stored without the faceless phrase; Task 2 appends `FACELESS` when building prompts.

- [ ] **Step 1: Write the failing test** `test_new_series_has_the_frame_characters` in `tests/test_film_flow.py`: POST `/api/v1/films/series` with the `business` fixture → 201/200; response character keys `== ["UMAR", "KAKEK"]` both with kind `frame`, `style == DEFAULT_STYLE`, `plan_status == "none"`; a viewer from `other_user` without access gets 403/404. Add `test_character_key_must_be_unique_per_series` (second `UMAR` → 422).
- [ ] **Step 2: Run** `.venv/Scripts/pytest tests/test_film_flow.py -v` → FAIL (404 route).
- [ ] **Step 3: Implement** models, migration (mirror `e5b8f2a7c3d1_local_render_jobs.py`; add `style` with `server_default="anime"`), settings, `create_series`, the three endpoints, router include.
- [ ] **Step 4: Run** the tests → PASS; also `.venv/Scripts/pytest tests/test_local_render.py -v` → still PASS.
- [ ] **Step 5: Commit** `Film: series, plan, characters, episodes and shots data model`.

---

### Task 2: Flow prompt builder and shot validator (pure functions)

**Files:**
- Create: `backend/app/services/film_rules.py`
- Test: `backend/tests/test_film_rules.py`

**Interfaces:**
- Consumes: models from Task 1 (`FilmSeries`, `FilmCharacter`, `FilmShot`), `FACELESS`.
- Produces:
  - `FORBIDDEN_ON_SCREEN: tuple[str, ...]` — lowercase terms that may not appear in on-screen fields: `"prophet", "messenger of god", "muhammad", "rasulullah", "rasul", "nabi", "ibrahim", "abraham", "ismail", "ishmael", "ishaq", "isaac", "yaqub", "jacob", "hajar", "hagar", "sarah", "abdullah bin abdul muthalib", "aminah", "khadijah", "aisyah", "aishah", "hafsah", "fatimah", "zainab", "ummu salamah", "hasan", "husain", "ali bin abi thalib"`. The series' `extra_forbidden` names are added at call time.
  - `count_words(text: str) -> int`.
  - `validate_shots(shots: list[dict], characters: dict[str, FilmCharacter], *, first_number: int, count: int, frame: bool, extra_forbidden: Sequence[str] = ()) -> list[str]` — returns Indonesian problem strings, empty when valid. Shot dicts use the `FilmShot` field names. Checks: exactly `count` shots numbered `first_number..first_number+count-1`; `actions` cover 0→8 with `from < to`, contiguous, ending at 8; every key in `characters` list and `dialogue.speaker` exists in `characters`; on-screen fields (`start_frame`, `camera`, `location`, every `actions[].text`, `dialogue.speaker`) contain no `FORBIDDEN_ON_SCREEN` / `extra_forbidden` term (case-insensitive, word-boundary); `frame=True` → every shot's `characters` is a non-empty subset of `{"UMAR","KAKEK"}`; `frame=False` → no shot contains `UMAR` or `KAKEK` (in `characters` or as speaker); dialogue ≤ 15 words, narration ≤ 18 words; `source_ref` non-empty.
  - `has_missing_reference(shots: Iterable[FilmShot | dict]) -> bool` — `"[PERLU RUJUKAN]"` in narration, dialogue line or source_ref.
  - `build_flow_prompt(series: FilmSeries, characters: dict[str, FilmCharacter], shot: FilmShot) -> str` — exact template below (lines omitted only where noted).
  - `picture_prompt(series, characters, shot) -> str` = `f"{series.style}, {shot.start_frame}, " + "; ".join(f"{c.description}, {FACELESS}" for on-screen chars) + ", all characters faceless, no text"`.
  - `sheet_prompt(series, character) -> str` = `f"{series.style}, character turnaround sheet, front, side and back view, full body, {character.description}, {FACELESS}, plain light background, no text"`.

Template (exact; `{a}-{b}s` per action; DIALOGUE line omitted when `dialogue` is None):
```
STYLE: {series.style}, 16:9, 24fps.
CHARACTERS (identical every scene):
  - {KEY}: {description}, {FACELESS}.
SETTING: {location}
CAMERA: {camera}
ACTION (0-8s):
  {from}-{to}s  {text}
DIALOGUE: {speaker} ({tone}, Indonesian): "{line}"
AUDIO: {ambience}. No music.
RULES: no text or subtitles on screen; no music; the Prophet (peace be upon him) never appears; ALL characters are faceless (blank smooth faces, no eyes/nose/mouth, or face in shadow); no lip movement; no blood; gentle, child-friendly.
```

- [ ] **Step 1: Write failing tests:** `test_prompt_has_every_fixed_block` (build with one guide + one companion; assert each of `STYLE:`, both character lines ending in the FACELESS phrase, `ACTION (0-8s):`, `0-3s`, `No music.`, the RULES line verbatim, and `DIALOGUE: UMAR (whispering, Indonesian): "Mereka berangkat malam ini"`); `test_prompt_without_dialogue_has_no_dialogue_line`; `test_validator_flags_forbidden_and_long_lines` (a shot with `start_frame="the Prophet walks"` → one problem mentioning "adegan 1"; 19-word narration → problem; 16-word dialogue → problem; unknown speaker → problem; actions ending at 6 → problem); `test_validator_accepts_a_clean_part`; `test_frame_and_story_shots_keep_their_casts` (frame shot with `ABU_BAKR` → problem; story shot with `UMAR` speaking → problem); `test_prophets_and_their_families_are_banned_on_screen` (`start_frame` mentioning "Ibrahim", "Hajar" or an `extra_forbidden` name → problem each; the same names in `narration` → no problem); `test_missing_reference_marker_detected`.
- [ ] **Step 2: Run** `.venv/Scripts/pytest tests/test_film_rules.py -v` → FAIL (import error).
- [ ] **Step 3: Implement** `film_rules.py`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `Film: Flow prompt template and script rules check`.

---

### Task 3: Episode plan — one ordered story from Prophet Ibrahim to the Prophet's ﷺ passing

**Files:**
- Create: `backend/app/services/film_llm.py`, `backend/app/services/film_plan.py`
- Modify: `backend/app/workers/tasks.py` (task `karyawan.write_film_plan`), `backend/app/api/v1/films.py`
- Test: `backend/tests/test_film_plan.py`

**Interfaces:**
- Consumes: `ContentFactory._visual_planners()`, `ContentFactory._run_llm(...)`, `ProviderBusyError` (same import as `content_factory.py`), `FilmSeries`, `FilmPlanItem`, `FORBIDDEN_ON_SCREEN` (only to word the rules in the prompt).
- Produces:
  - `free_json_call(db, business, *, system: str, prompt: str, max_tokens: int) -> dict` in `film_llm.py` — loops over `ContentFactory(db)._visual_planners()` calling `_run_llm(business=, role_key="scriptwriter", system=, prompt=, task_type="script", max_tokens=, provider=, model=)`; busy → next planner; all busy → re-raise the first `ProviderBusyError`; `[{}]` (none configured) → `ValidationError("Model gratis (VISUAL_PLANNING_PROVIDER) belum diatur.")`; reply not a JSON object → `ValidationError("Balasan model tidak bisa dibaca.")`. Test `test_free_json_call_never_uses_the_agent_model` (no planner → error, `_run_llm` not called).
  - `FilmPlanWriter(db).write(series_id: uuid.UUID) -> FilmSeries` — refuses when any plan item already has an `episode_id` (`ValidationError("Daftar episode sudah dipakai; sunting per item saja.")`). Sets `plan_status="drafting"`, asks the free model once for JSON `{"items": [{"title","era","summary","key_events": [...],"source_book"}]}` and stores them as positions 1..n. Accept only `40 <= n <= 70`; else re-ask with the problem (at most 2 re-asks), then `plan_status="draft_failed"`, `plan_error=...`. Success → `plan_status="needs_approval"`. Busy/failed handling as in Task 4 (no half-written items).
  - The prompt states: one continuous chronological story for children; starts with Prophet Ibrahim (his search for the truth, Hajar and Ismail in the valley, Zamzam, building the Ka'bah), then Ismail's descendants to Quraisy, Abdul Muthalib, the Year of the Elephant, the Prophet's ﷺ birth, and so on through the Sirah to his passing; each item fits a 5-minute episode; `source_book` per the Global Constraints rule; no invented events.
  - `FilmService.edit_plan_item(item, changes)` (title, era, summary, key_events, source_book), `add_plan_item(series, after_position, fields)`, `delete_plan_item(item)`, `move_plan_item(item, new_position)` — positions stay 1..n without gaps; items with an `episode_id` cannot be deleted or moved; any edit sets `plan_status` back to `needs_approval` if it was `approved`.
  - `FilmService.approve_plan(series, user)` — `plan_status` must be `needs_approval`; sets `approved`; then starts the first episode with `create_next_episode(series)` (Task 4) if the series has none yet.
  - API: `POST /films/series/{id}/plan` (generate/regenerate), `GET /films/series/{id}/plan`, `PATCH /films/plan-items/{id}`, `POST /films/series/{id}/plan-items {after_position, ...}`, `DELETE /films/plan-items/{id}`, `POST /films/plan-items/{id}/move {position}`, `POST /films/series/{id}/plan/approve` (manager; GET viewer).

- [ ] **Step 1: Write failing tests:** `test_plan_starts_with_ibrahim_and_is_ordered` (fake reply of 45 items → `needs_approval`, positions 1..45, the prompt sent contains "Ibrahim", "Ka'bah", "Qashashul Anbiya", "Ar-Rahiq Al-Makhtum"); `test_too_short_plan_is_reasked_then_fails` (10 items ×3 → `draft_failed`, zero items); `test_move_and_delete_keep_positions_contiguous`; `test_editing_an_approved_plan_needs_approval_again`; `test_items_with_episodes_are_locked` (delete/move → 422); `test_approving_the_plan_starts_episode_one` (after Task 4 exists; mark `xfail(strict=True)` until then, remove the mark in Task 4).
- [ ] **Step 2: Run** `.venv/Scripts/pytest tests/test_film_plan.py -v` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS (the xfail counts as expected).
- [ ] **Step 5: Commit** `Film: ordered episode plan from Prophet Ibrahim onward`.

---

### Task 4: Script writer on the free model

**Files:**
- Create: `backend/app/services/film_script.py`
- Modify: `backend/app/workers/tasks.py` (task `karyawan.write_film_script`), `backend/app/api/v1/films.py`, `backend/app/services/film_service.py`
- Test: `backend/tests/test_film_script.py`

**Interfaces:**
- Consumes: `free_json_call` (Task 3), `ProviderBusyError`, `validate_shots`, models, `FilmPlanItem`.
- Produces:
  - `FilmService.create_next_episode(series, target_seconds: int = 300) -> FilmEpisode | None` — requires `plan_status == "approved"`; takes the lowest-position plan item without `episode_id` (None when the plan is finished); creates `ContentProject(title=item.title, content_type="film_episode", status="drafting")`, episode `number = item.position`, `plan_item_id`, `status="drafting"`, sets `item.episode_id`, then queues `write_film_script.delay(str(episode.id))` (inline when `settings.celery_task_always_eager`, pattern `local_render.queue_assembly`).
  - `FilmScriptWriter(db).write(episode_id: uuid.UUID) -> FilmEpisode`:
    1. Delete existing shots of the episode (fresh start).
    2. **Outline call** — the prompt includes the plan item (title, era, summary, key events, source book) and, for continuity, the title + summary + lesson of every earlier episode in plan order (approved ones use their own `lesson`; others the plan summary). Reply → JSON `{"title", "lesson", "characters": [{"key","name","description"}], "parts": [{"title","shots": int,"summary","source_ref"}]}`; The writer forces the structure: `parts[0]` must be `{"title": "Pembuka", "shots": 2, "frame": true}` and the last part `{"title": "Penutup", "shots": 2, "frame": true}`; middle parts `frame: false`; `sum(parts.shots)` must equal the shot count. Opening frame: Umar asks, Kakek starts telling (episode 2+ recalls the previous episode); closing frame: Kakek gives the lesson, Umar responds. New character keys are added to the series as `kind="companion"`; existing keys are reused unchanged.
    3. **One call per part** → JSON `{"shots": [...]}` with that part's numbers; run `validate_shots`; validated with `frame=part.frame` and the series' `extra_forbidden`; on problems re-ask with the problem list appended, at most `REPAIR_ATTEMPTS = 2` re-asks per call; still invalid → raise `ValidationError("Naskah tidak lolos pemeriksaan: " + "; ".join(problems[:5]))`.
    4. Save shots (`start_seconds = (number-1)*8`, `approval="needs_approval"`), episode `title`, `lesson`, `status="needs_approval"`, `error=""`.
    - Every model call goes through `free_json_call`.
    - Any exception → rollback shots, `status="draft_failed"`, `error=str(exc)[:1000]`, commit, swallow in the Celery task (log), re-raise in direct calls.
  - Prompt content the writer sends (both passes) must state: series `rules_note`, the content rules table of spec §3 (rendered in English), the plan item's source book, child audience, the frame-story rule, Indonesian dialogue/narration with the word limits, 8-second shots with `actions` split over 0–8 s, mark unsupported claims with `[PERLU RUJUKAN]`, the series characters with keys, and "never put any prophet (Muhammad ﷺ, Ibrahim, Ismail, …), any prophet's wife or close family, Ahlul Bait, or the Prophet's ﷺ parents on screen or give them dialogue; tell their words only in narration (e.g. 'Rasulullah ﷺ bersabda…', 'Nabi Ibrahim berdoa…'); show their stories through landscapes, objects, animals and ordinary faceless people".
  - API: `POST /films/series/{id}/next-episode` (manager) → episode JSON (409/422 when the plan is not approved, an episode is still drafting, or the plan is finished); `POST /films/episodes/{id}/regenerate` (manager; allowed in `draft_failed`/`needs_approval`) → requeues; `GET /films/episodes/{id}` (viewer) → episode + shots (all fields) + `flow_prompt` per shot **only when the shot is approved** (else `null`).

- [ ] **Step 1: Write failing tests** (fake `_run_llm` returns queued JSON replies; set `settings.visual_planning_provider/model` and monkeypatch `provider_is_configured` → True):
  - `test_episode_script_has_38_shots_of_8_seconds` — outline with parts `[2 frame, 18, 16, 2 frame]`, four clean part replies → `status == "needs_approval"`, 38 shots, `start_seconds` of shot 38 == 296, shots 1–2 and 37–38 cast only `UMAR`/`KAKEK`, a new companion `ABU_BAKR` added with kind `companion`; every prompt sent contains the plan item's `source_book` and `"[PERLU RUJUKAN]"`.
  - `test_outline_without_frame_parts_is_reasked` — outline missing "Penutup" → re-asked; second outline correct → success.
  - `test_episode_two_prompt_recalls_episode_one` — with episode 1 approved (lesson "Tawakal kepada Allah"), the outline prompt for episode 2 contains episode 1's title and that lesson.
  - `test_bad_shots_are_repaired_then_fail_cleanly` — part reply invalid 3 times → `status == "draft_failed"`, `"tidak lolos"` in `error`, zero shots stored; and a variant where the 2nd attempt is clean → success with exactly 2 calls for that part.
  - `test_busy_model_marks_draft_failed_and_retry_starts_over` — part 2 raises `ProviderBusyError("... until 14:00")` for every planner → `draft_failed`, `"14:00"` in `error`, zero shots; then `POST .../regenerate` with clean replies → `needs_approval`, 38 shots.
  - `test_no_free_planner_configured_is_refused` — empty provider → `draft_failed` with "Model gratis".
  - `test_unapproved_shots_have_no_flow_prompt` — `GET /films/episodes/{id}` → every `flow_prompt is None`.
- [ ] **Step 2: Run** `.venv/Scripts/pytest tests/test_film_script.py -v` → FAIL.
- [ ] **Step 3: Implement** writer, Celery task, endpoints; remove the `xfail` mark from Task 3's `test_approving_the_plan_starts_episode_one`.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `Film: free model writes each planned episode scene by scene, with the Umar and Kakek frame`.

---

### Task 5: Owner approval, rejection with notes, edits after approval

**Files:**
- Modify: `backend/app/services/film_service.py`, `backend/app/services/film_script.py`, `backend/app/api/v1/films.py`
- Test: `backend/tests/test_film_flow.py`

**Interfaces:**
- Consumes: `has_missing_reference`, `validate_shots`, `FilmScriptWriter`.
- Produces:
  - `FilmService.approve_episode(episode, user) -> FilmEpisode` — requires `status == "needs_approval"`, no shot in `rewrite_requested`, and `not has_missing_reference(shots)` (else `ValidationError("Masih ada [PERLU RUJUKAN] di adegan …")`). Sets all shots `approved`, episode `approved`, `approved_by_user_id`, `approved_at`, records `record_audit(...)`, then calls `FilmPictures(db).queue_episode(episode)` (Task 6; in this task call through a no-op seam so tests pass before Task 6), then `create_next_episode(series)` so the next script is written right away (skip when another episode of the series is already `drafting`/`needs_approval`/`draft_failed`, or the plan is finished).
  - `FilmService.reject_episode(episode, user, notes: dict[int, str]) -> FilmEpisode` — `notes` maps shot number → note (at least one). Marks those shots `rewrite_requested` with `owner_note`, then `FilmScriptWriter.rewrite_shots(episode.id, numbers)` which re-asks the free model for only those shots (same validation and repair rules, notes included in the prompt) and sets them back to `needs_approval`; episode stays/returns `needs_approval`.
  - `FilmService.edit_shot(shot, changes: dict) -> FilmShot` — allowed keys: `camera, start_frame` (free: approval unchanged) and `location, actions, dialogue, narration, ambience` (content: if the shot was `approved` it becomes `needs_approval`). Validates the single shot with `validate_shots(..., first_number=shot.number, count=1)`. Changing `start_frame` on an approved shot queues a redraw (Task 6 seam).
  - `FilmService.approve_shot(shot, user)` — only when the episode is `approved` and the shot is `needs_approval`; sets `approved`.
  - API: `POST /films/episodes/{id}/approve`, `POST /films/episodes/{id}/reject {notes: {"3": "..."}}`, `PATCH /films/shots/{id}`, `POST /films/shots/{id}/approve` (all manager).

- [ ] **Step 1: Write failing tests:** `test_approve_marks_every_shot_and_records_who`; `test_approving_episode_one_writes_episode_two` (episode 2 exists with `status` `needs_approval` after the faked writer; approving episode 2 while episode 3 is already drafting does not create another episode); `test_missing_reference_blocks_approval` (one narration containing `[PERLU RUJUKAN]` → 422 naming the shot number); `test_reject_rewrites_only_the_noted_shots` (notes for shots 3 and 7 → the fake LLM is called once with both numbers and both notes in the prompt; other shots' text unchanged; status `needs_approval`); `test_editing_dialogue_after_approval_needs_reapproval` (PATCH dialogue on an approved shot → `approval == "needs_approval"` and `GET` returns `flow_prompt is None` for it; PATCH `camera` on another approved shot → stays `approved`); `test_edit_cannot_put_the_prophet_on_screen` (PATCH `start_frame` containing "Nabi" or "Hajar" → 422).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `.venv/Scripts/pytest tests/test_film_flow.py tests/test_film_script.py -v` → PASS.
- [ ] **Step 5: Commit** `Film: owner approves or sends back scenes; content edits need approval again`.

---

### Task 6: Pictures on the laptop (character sheets + start frames)

**Files:**
- Create: `backend/app/services/film_pictures.py`
- Modify: `backend/app/services/local_render.py`, `backend/app/api/v1/render_agent.py`, `backend/app/api/v1/films.py`, `tools/render-agent/render_agent.py`
- Test: `backend/tests/test_film_flow.py`

**Interfaces:**
- Consumes: `LocalRenderJob` (+`style`), `LocalRenderService.claim/complete`, `IMAGE_SIZE["16:9"] == (1344, 768)`, `picture_prompt`, `sheet_prompt`.
- Produces:
  - `FilmPictures(db).queue_episode(episode) -> int` — one `kind="image", style="film3d"` job per on-screen character without `sheet_asset_id` (`scene_key=f"film-sheet:{character.id}"`) and per approved shot without `frame_asset_id` (`scene_key=f"film-shot:{shot.id}"`), `project_id=episode.project_id`, 1344×768, `status="pending"`. Does **not** require the agent to be online. Skips keys that already have an active job. Returns jobs added.
  - `FilmPictures(db).redraw_shot(shot)` / `redraw_character(character)` — cancel active job for that key (status `failed`, error "Diganti gambar baru"), clear the asset id, queue one new job.
  - `FilmPictures(db).attach(job, asset)` — sets `FilmShot.frame_asset_id` or `FilmCharacter.sheet_asset_id` from the `scene_key`.
  - `LocalRenderService.complete`: for `job.style == "film3d"` save as `film-{scene}.png`, asset name `"Film picture (laptop)"`, meta `model="film3d"`, call `FilmPictures.attach`, and **skip** `_maybe_finish` (no story-video assembly).
  - `LocalRenderService.watchdog`: ignore jobs with `style == "film3d"` (they wait for the laptop).
  - Claim response gains `"style": job.style`.
  - API: `POST /films/shots/{id}/redraw`, `POST /films/characters/{id}/redraw` (manager).
  - Render agent: `draw_picture` picks the checkpoint by `job.get("style")`: `"anime"` → current Animagine workflow unchanged; `"film3d"` → config key `film_checkpoint` (required; if missing, `fail` the job with `"Set 'film_checkpoint' in ~/.karyawan-render-agent.json"`), `steps=30, cfg=5.5, sampler "dpmpp_2m", scheduler "karras"`, no Animagine quality tags, negative prompt `FILM_NEGATIVE = "face, eyes, nose, mouth, lips, facial features, text, letters, watermark, logo, blood, gore, photo, realistic skin"`. Document `film_checkpoint` in the module docstring. Checkpoint choice is the builder's, licence must allow commercial use (note it in the docstring).

- [ ] **Step 1: Write failing tests:** `test_approval_queues_sheets_and_frames` (approve an episode with 38 shots and 3 on-screen characters (`UMAR`, `KAKEK`, `ABU_BAKR`) → 41 `film3d` jobs, claim returns `style == "film3d"` and size 1344×768; completing a shot job sets `frame_asset_id`; completing does not create a `video` asset nor change project status to `assembling`); `test_watchdog_leaves_film_jobs_waiting` (agent last seen 3 h ago, film jobs 2 h old → `watchdog()` returns 0, jobs still `pending`); `test_redraw_replaces_the_picture` (redraw on a shot with a frame → frame cleared, exactly one active job for that key).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** service, hooks, endpoints, agent change (replace the Task 5 seams with real calls).
- [ ] **Step 4: Run** `.venv/Scripts/pytest tests/test_film_flow.py tests/test_local_render.py -v` → PASS; `python -c "import ast,sys; ast.parse(open('../tools/render-agent/render_agent.py',encoding='utf-8').read())"` → no error.
- [ ] **Step 5: Commit** `Film: laptop draws faceless 3D character sheets and scene start pictures`.

---

### Task 7: Flow pack, daily quota, clip upload

**Files:**
- Modify: `backend/app/services/film_service.py`, `backend/app/api/v1/films.py`
- Test: `backend/tests/test_film_flow.py`

**Interfaces:**
- Consumes: `build_flow_prompt`, `probe_duration_seconds` (from `app.services.media`), storage `save_bytes`, `ContentAsset`, `MediaFile`.
- Produces:
  - `wib_today(now: datetime | None = None) -> date` (UTC+7).
  - `FilmService.today_quota(business_id, day: date | None = None) -> list[FilmShot]` — if a `FilmQuota` row exists for the day, return its shots; else pick the first `settings.film_daily_clips` shots that are `approved` and have no clip, ordered by episode `approved_at` then shot `number`, across the business's episodes, store the row, return them. Shots that are no longer `approved` are dropped from the returned list.
  - `FilmService.flow_pack(episode) -> dict` = `{"episode": {...}, "progress": {"done": int, "total": int}, "today": [shot ids in this episode], "characters": [{key, name, sheet_url|None}], "shots": [{id, number, start, end (e.g. "1:20"), approval, flow_prompt|None, frame_url|None, frame_pending: bool, sheet_urls: [...], clip_url|None, mode: "Frames to Video"}]}`; `flow_prompt` only for approved shots.
  - `FilmService.upload_clip(shot, data: bytes) -> FilmShot` — shot must be `approved`; reject (`ValidationError`, Indonesian) when not MP4 (`data[4:8] != b"ftyp"`), > 80 MB, or duration outside 6.0–10.0 s (skip the duration check only when `probe_duration_seconds` returns None). Saves `ContentAsset(asset_type="clip", meta={"film_shot_id": ..., "source": "google_flow", "ai_generated": True})` + `MediaFile`, replaces `clip_asset_id`. When every shot of the episode has a clip: episode `status="clips_complete"` and `notify_owner(episode.business_id, "✅ Semua {total} klip {title} sudah masuk.")` (Task 8 seam; no-op until then).
  - API: `GET /films/episodes/{id}/pack` (viewer); `POST /films/shots/{id}/clip` raw body (manager; read `await request.body()` like `render_agent.job_complete`); `GET /films/today?business_id=` (viewer) → today's quota across episodes.

- [ ] **Step 1: Write failing tests:** `test_today_quota_is_stable_for_the_day` (two calls same WIB day → same 5 ids; uploading one clip does not shift the list; next day → next 5 without clips; `wib_today(datetime(2026,12,12,18,0,tzinfo=utc)) == date(2026,12,13)`); `test_pack_shows_prompts_only_for_approved_shots`; `test_clip_upload_rejects_wrong_files_and_replaces` (PNG → 422, `<html>` → 422, 81 MB → 422, MP4 with probe 30.0 → 422, valid MP4 probe 8.0 → 200, second valid upload replaces `clip_url`); `test_last_clip_completes_the_episode`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `.venv/Scripts/pytest tests/test_film_flow.py -v` → PASS.
- [ ] **Step 5: Commit** `Film: daily Flow pack, quota and clip upload`.

---

### Task 8: Telegram link and reminders

**Files:**
- Create: `backend/app/services/telegram.py`, `backend/app/services/film_reminders.py`
- Modify: `backend/app/workers/tasks.py`, `backend/app/workers/celery_app.py`, `backend/app/api/v1/films.py`, `backend/app/services/film_service.py` (replace `notify_owner` seam)
- Test: `backend/tests/test_telegram.py`

**Interfaces:**
- Produces:
  - `TelegramService(db)`: `enabled() -> bool` (token set); `send(chat_id: str, text: str) -> bool` (httpx POST `https://api.telegram.org/bot{token}/sendMessage`, `disable_web_page_preview=True`, timeout 15 s; any error → log, return False, never raise); `start_link(user) -> dict` = `{"code": 8 uppercase alnum, "deep_link": f"https://t.me/{username}?start={code}" or None, "expires_at"}` (30 min); `poll() -> int` — `getUpdates?offset=&timeout=0`, stores the new offset in `TelegramState`, for a message `/start <code>` matching an unexpired code sets `chat_id`, `linked_at`, clears the code and replies `"Tersambung ✅ Pengingat Film Sirah akan dikirim ke sini."`; returns updates handled; `chat_ids_for_business(business_id) -> list[str]` (linked chats of the business owner).
  - `notify_owner(db, business_id, text: str, title: str = "Film Sirah")` in `film_reminders.py` — always creates a `Notification(business_id=..., user_id=owner, title=title, message=text)`, then sends to every linked chat.
  - `morning_reminder(db, now=None) -> int` / `afternoon_reminder(db, now=None) -> int` — per business with approved episodes still missing clips: morning text `"🎬 Film Sirah · {episode title}\nJatah hari ini: adegan {comma-separated numbers} ({n} klip) · progres {done}/{total}\n{settings.app_frontend_url}/films?episode={id}"` (one message per episode in today's quota); afternoon only for quota shots still without a clip: `"⏰ Masih ada {k} klip jatah hari ini yang belum diunggah: adegan {numbers}.\n{link}"`. Nothing sent when nothing is waiting. Returns messages created.
  - Celery tasks `karyawan.telegram_poll` (beat `crontab(minute="*")`, no-op when disabled), `karyawan.film_morning_reminder` (`crontab(hour=0, minute=0)`), `karyawan.film_afternoon_reminder` (`crontab(hour=9, minute=0)`); each wraps its body in try/except + log.
  - API: `POST /films/telegram/link` (any logged-in user) → `start_link`; `GET /films/telegram/status` → `{"enabled": bool, "linked": bool}`.

- [ ] **Step 1: Write failing tests** (monkeypatch `httpx.post`/`httpx.get` in `app.services.telegram`): `test_start_code_links_the_chat` (fake getUpdates returns `/start ABCD1234` from chat 777 → link stored, offset advanced, a reply sent to 777; an expired code is ignored); `test_morning_reminder_lists_today_shots` (approved episode, 38 shots, 10 clips → message contains `"adegan 11, 12, 13, 14, 15 (5 klip) · progres 10/38"` and `/films?episode=`); `test_afternoon_reminder_only_when_quota_unfinished` (all 5 uploaded → 0 messages); `test_reminders_survive_missing_or_failing_telegram` (token empty → Notification created, no HTTP; httpx raising → Notification created, function returns normally).
- [ ] **Step 2: Run** `.venv/Scripts/pytest tests/test_telegram.py -v` → FAIL.
- [ ] **Step 3: Implement** services, tasks, beat entries, endpoints.
- [ ] **Step 4: Run** `.venv/Scripts/pytest tests -q` → all PASS.
- [ ] **Step 5: Commit** `Film: Telegram link and daily Flow reminders`.

---

### Task 9: Frontend — Film Sirah page and Telegram link

**Files:**
- Create: `frontend/src/app/(app)/films/page.tsx`, `frontend/src/components/film-script-review.tsx`, `frontend/src/components/film-flow-pack.tsx`, `frontend/src/components/telegram-link-card.tsx`
- Modify: `frontend/src/components/app-shell.tsx` (nav item `{ href: "/films", label: "Film Sirah", icon: Clapperboard }` after Content Studio, plus its title map entry), `frontend/src/lib/api.ts` (add `postBinary<T>(path: string, body: Blob, contentType: string)` using the same auth/error handling as `api<T>`), `frontend/src/app/(app)/settings/integrations/page.tsx` (render `<TelegramLinkCard />`)

**Interfaces:**
- Consumes: endpoints from Tasks 1–8 exactly as named there.
- Produces (UI, Indonesian copy):
  - `/films` without `episode`: series list (create series button); per series the **Daftar episode** panel: "Susun daftar episode" (POST plan), status/error with "Coba lagi", the ordered list (position, era, title, summary, source) with edit, add-after, delete, move up/down (locked items show a lock), and "Setujui daftar episode" with the line "Periksa urutan dan isinya bersama ustadz."; after approval a "Episode berikutnya" button only when no episode is drafting/awaiting approval; episode cards with status badge (`drafting` "Sedang ditulis…", polling every 10 s; `draft_failed` shows `error` + "Coba lagi"; `needs_approval` "Perlu disetujui"; `approved` progress `10/38`), and a "Jatah hari ini" strip from `GET /films/today`.
  - `/films?episode=<id>` with status `needs_approval`: `FilmScriptReview` — table of shots (number, time, location, actions, dialogue, narration, source); per-shot note box; buttons "Setujui naskah" (disabled with reason when any `[PERLU RUJUKAN]` is present) and "Kirim catatan & tulis ulang"; reminder line: "Cek dulu ke ustadz sebelum menyetujui."
  - status `approved`/`clips_complete`: `FilmFlowPack` — today's shots first, then all; per shot card as in the spec mockup: picture (or "Gambar belum jadi — laptop sedang menggambar"), "Unduh gambar", sheet links, prompt in a `<pre>` with "Salin prompt" (`navigator.clipboard.writeText`, toast "Prompt disalin"), mode hint "Mode Flow: Frames to Video", "Unggah klip" file input (`accept="video/mp4"`, sends via `postBinary`, shows server error text), "Gambar ulang", and an inline edit for camera/dialogue/narration with the warning "Mengubah dialog/narasi perlu disetujui lagi". Shots needing re-approval show "Perlu disetujui" + "Setujui adegan".
  - `TelegramLinkCard`: status from `/films/telegram/status`; if not enabled: "Bot Telegram belum diatur di server (TELEGRAM_BOT_TOKEN)."; else button "Hubungkan Telegram" → shows code + deep link + "Kirim /start KODE ke bot".

- [ ] **Step 1: Implement** the files above (follow `local-render-panel.tsx` for React Query/toast patterns).
- [ ] **Step 2: Run** `cd ../frontend && npx tsc --noEmit && npm run lint` → no errors.
- [ ] **Step 3: Run** `cd ../frontend && STATIC_EXPORT=1 npx next build` → succeeds (proves no dynamic segment broke the export).
- [ ] **Step 4: Manual check** with the `run` skill: create a series and episode with a faked/real free model, approve, open the pack, copy a prompt, upload a small MP4.
- [ ] **Step 5: Commit** `Film: Film Sirah page, episode plan, Flow pack and Telegram link`.
