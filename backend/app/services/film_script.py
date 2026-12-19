"""Writes one Sirah episode scene by scene on the free model: outline first, then one call per part."""
from __future__ import annotations

import json
import logging
import math
import re
import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationError
from app.models.base import utcnow
from app.models.business import Business
from app.models.film import FilmCharacter, FilmEpisode, FilmPlanItem, FilmSeries, FilmShot
from app.services import hadith_library
from app.services.film_llm import UnreadableReplyError, free_json_call
from app.services.film_references import SYSTEM as RESEARCH_SYSTEM
from app.services.film_references import find_refs, refs_block, source_problem
from app.services.film_rules import (
    AUTHENTIC_REPORTS,
    FORBIDDEN_ON_SCREEN,
    MAX_DIALOGUE_WORDS,
    MAX_NARRATION_WORDS,
    MISSING_REF,
    forbidden_terms_in,
    SHOT_SECONDS,
    validate_shots,
)

log = logging.getLogger(__name__)

REPAIR_ATTEMPTS = 2
MAX_PART_SHOTS = 12
FRAME_SHOTS = 2
OPENING = "Pembuka"
CLOSING = "Penutup"
APPROVED_STATES = {"approved", "clips_complete"}
_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,39}$")

SYSTEM = (
    "You are the screenwriter of a children's 3D animated film series about the Sirah. "
    "Reply with one JSON object only, no commentary."
)

CONTENT_RULES = """CONTENT RULES (fixed, never break them):
- The Prophet Muhammad (peace be upon him): never shown, never voiced. His sayings are read by the narrator ("Rasulullah ﷺ bersabda..."). His presence is shown only through other people's reactions or the camera direction.
- ALL prophets (Ibrahim, Ismail, Ishaq, ...): same rule, never shown and never voiced. Tell their stories in narration, with scenes of landscapes, objects, animals and ordinary faceless people.
- The Prophet's wives and Ahlul Bait; the wives and close family of any prophet (Hajar, Sarah, ...); the Prophet's parents (Abdullah, Aminah): never shown, only told by the narrator.
- Companions (sahabat): may appear WITHOUT faces: from behind, face in deep shadow, or out of frame.
- Frame story: UMAR (fictional boy, about 10) and KAKEK (fictional grandfather), both faceless, in the present day (a simple Indonesian house, late afternoon). The episode OPENS with 2 shots where Umar asks and Kakek starts telling; then the scene moves to the past. The episode CLOSES with 2 shots where Kakek gives the lesson and Umar responds. UMAR and KAKEK NEVER appear in past scenes; past characters NEVER appear in frame scenes.
- Every character has NO face at all (including fictional and ordinary people): blank smooth face with no eyes, nose or mouth, or the face fully in shadow. Dialogue exists, with no lip movement.
- War: first-person POV only (hands holding a sword or shield, dust, banners, sounds). No blood, no enemy faces, no casualties.
- Language: simple Indonesian for children. Each episode has ONE lesson, stated at the end.
- Sources: use the source book of the plan item; every part records its source. Mark every sentence that is not backed by a report with [PERLU RUJUKAN]; a script containing it cannot be approved.
- No text or subtitles on screen. NO MUSIC at all: only dialogue, narrator and ambience.

""" + AUTHENTIC_REPORTS


def shot_count(target_seconds: int) -> int:
    return max(1, math.ceil(target_seconds / SHOT_SECONDS))


class _Invalid(Exception):
    """A reply the writer can ask the model to fix."""


def _text(value, limit: int | None = None) -> str:
    out = value.strip() if isinstance(value, str) else ""
    return out[:limit] if limit else out


class FilmScriptWriter:
    def __init__(self, db: Session):
        self.db = db
        # The episode's verified texts; None when the hadith library is not used.
        self._refs: list[dict] | None = None

    # ------------------------------------------------------------ public

    def write(self, episode_id: uuid.UUID) -> FilmEpisode:
        episode = self.db.get(FilmEpisode, episode_id)
        if not episode:
            raise NotFoundError("Film episode not found.")
        self.db.execute(delete(FilmShot).where(FilmShot.episode_id == episode.id))
        episode.status = "drafting"
        episode.error = ""
        episode.draft_started_at = utcnow()
        self.db.commit()
        try:
            self._write(episode.id)
        except BaseException as exc:
            self._fail(episode_id, exc)
            raise
        self.db.refresh(episode)
        return episode

    def rewrite_shots(self, episode_id: uuid.UUID, numbers: list[int]) -> None:
        """Re-ask the free model for only these shots, with the owner's notes. On failure nothing changes."""
        episode = self.db.get(FilmEpisode, episode_id)
        if not episode:
            raise NotFoundError("Film episode not found.")
        series = self.db.get(FilmSeries, episode.series_id)
        business = self.db.get(Business, episode.business_id)
        item = self.db.get(FilmPlanItem, episode.plan_item_id) if episode.plan_item_id else None
        if not item:
            raise ValidationError("Episode ini tidak punya item di daftar episode.")
        shots = {s.number: s for s in self.db.scalars(select(FilmShot).where(FilmShot.episode_id == episode.id))}
        wanted = sorted(set(numbers))
        if not wanted or any(n not in shots for n in wanted):
            raise ValidationError("Adegan yang ditulis ulang tidak ditemukan.")
        total = len(shots)
        known = {c.key: c for c in self._characters(series.id)}
        self._refs = episode.refs

        def is_frame(number: int) -> bool:
            return number <= FRAME_SHOTS or number > total - FRAME_SHOTS

        def parse(data: dict) -> list[dict]:
            raw = data.get("shots") if isinstance(data, dict) else None
            if not isinstance(raw, list):
                raise _Invalid(["balasan harus berisi daftar 'shots'"])
            by_number = {s.get("number"): s for s in raw if isinstance(s, dict)}
            if len(raw) != len(wanted) or sorted(k for k in by_number if isinstance(k, int)) != wanted:
                raise _Invalid([f"harus berisi tepat adegan {', '.join(map(str, wanted))}"])
            rows: list[dict] = []
            problems: list[str] = []
            for number in wanted:
                part = {"title": shots[number].part_title, "shots": 1, "frame": is_frame(number)}
                try:
                    rows.extend(self._parse_part({"shots": [by_number[number]]}, known, series, part, number))
                except _Invalid as exc:
                    problems.extend(exc.args[0])
            if problems:
                raise _Invalid(problems)
            return rows

        rows = self._ask(
            business,
            lambda problem: self._rewrite_prompt(
                series, item, list(known.values()), episode, [shots[n] for n in wanted], is_frame, problem
            ),
            parse,
            max_tokens=6000,
        )
        for row in rows:
            shot = shots[row["number"]]
            for key, value in row.items():
                setattr(shot, key, value)
            shot.approval = "needs_approval"
            shot.frame_asset_id = None  # redrawn when the episode is approved again
        self.db.commit()

    def _rewrite_prompt(self, series, item, characters, episode, targets, is_frame, problem: str) -> str:
        blocks = []
        for shot in targets:
            kind = (
                "FRAME story shot (only UMAR and KAKEK)"
                if is_frame(shot.number)
                else "STORY shot (UMAR and KAKEK must NOT appear)"
            )
            current = {
                "number": shot.number,
                "location": shot.location,
                "characters": shot.characters,
                "start_frame": shot.start_frame,
                "camera": shot.camera,
                "actions": shot.actions,
                "dialogue": shot.dialogue,
                "narration": shot.narration,
                "ambience": shot.ambience,
                "source_ref": shot.source_ref,
            }
            blocks.append(
                f"Shot {shot.number} ({kind}, part: {shot.part_title})\n"
                f"Current version: {json.dumps(current, ensure_ascii=False)}\n"
                f"Owner note: {shot.owner_note}"
            )
        numbers = ", ".join(str(s.number) for s in targets)
        text = (
            f"Rewrite ONLY shots {numbers} of the episode, following the owner's notes.\n\n"
            + self._context(series, item, characters)
            + f"\nEpisode title: {episode.title}; lesson: {episode.lesson}\n\n"
            + "\n\n".join(blocks)
            + f"\n\nWrite exactly {len(targets)} shots numbered {numbers}.\n"
            'Reply with JSON: {"shots": [{"number": int, "location": str, "characters": [KEY], '
            '"start_frame": str (English, the first frame), "camera": str, '
            '"actions": [{"from": int, "to": int, "text": str (English)}], '
            '"dialogue": {"speaker": KEY, "tone": str, "line": str (Indonesian)} or null, '
            '"narration": str (Indonesian, may be empty), "ambience": str, "source_ref": str}]}.\n'
        )
        if problem:
            text += f"\nYour previous reply was rejected: {problem}. Fix these and answer again.\n"
        return text

    # ------------------------------------------------------------ internals

    def _fail(self, episode_id: uuid.UUID, exc: BaseException) -> None:
        self.db.rollback()
        self.db.execute(delete(FilmShot).where(FilmShot.episode_id == episode_id))
        episode = self.db.get(FilmEpisode, episode_id)
        if episode:
            episode.status = "draft_failed"
            episode.error = str(getattr(exc, "message", exc))[:1000]
        self.db.commit()

    def _write(self, episode_id: uuid.UUID) -> None:
        episode = self.db.get(FilmEpisode, episode_id)
        series = self.db.get(FilmSeries, episode.series_id)
        business = self.db.get(Business, episode.business_id)
        item = self.db.get(FilmPlanItem, episode.plan_item_id) if episode.plan_item_id else None
        if not item:
            raise ValidationError("Episode ini tidak punya item di daftar episode.")
        count = shot_count(episode.target_seconds or 300)
        stored = {c.key: c for c in self._characters(series.id)}
        self._refs = None if hadith_library.is_empty(self.db) else find_refs(self.db, item, self._ask_research(business))

        outline = self._ask(
            business,
            lambda problem: self._outline_prompt(series, item, list(stored.values()), count, problem),
            lambda data: self._parse_outline(data, count, series.extra_forbidden or []),
            max_tokens=4000,
        )
        known = dict(stored)
        added: list[FilmCharacter] = []
        for entry in outline["characters"]:
            if entry["key"] in known:
                continue
            character = FilmCharacter(
                series_id=series.id,
                key=entry["key"],
                name=entry["name"],
                kind="companion",
                description=entry["description"],
            )
            known[entry["key"]] = character
            added.append(character)

        rows: list[dict] = []
        number = 1
        for part in outline["parts"]:
            first = number
            shots = self._ask(
                business,
                lambda problem, part=part, first=first: self._part_prompt(
                    series, item, list(known.values()), outline, part, first, count, problem
                ),
                lambda data, part=part, first=first: self._parse_part(
                    data, known, series, part, first
                ),
                max_tokens=6000,
            )
            rows.extend(shots)
            number += part["shots"]

        # Persist once, at the end, so a failure never leaves a half-written episode.
        for character in added:
            self.db.add(character)
        for row in rows:
            self.db.add(FilmShot(episode_id=episode.id, approval="needs_approval", **row))
        episode.refs = self._refs
        episode.title = outline["title"] or item.title
        episode.lesson = outline["lesson"]
        episode.status = "needs_approval"
        episode.error = ""
        self.db.commit()

    def _characters(self, series_id: uuid.UUID) -> list[FilmCharacter]:
        return list(
            self.db.scalars(
                select(FilmCharacter).where(FilmCharacter.series_id == series_id).order_by(FilmCharacter.created_at)
            )
        )

    def _ask(self, business, build_prompt, parse, *, max_tokens: int, system: str = SYSTEM):
        """One model call, re-asked with the problem list when the reply is unreadable or fails the checks."""
        problems: list[str] = []
        for _ in range(REPAIR_ATTEMPTS + 1):
            prompt = build_prompt("; ".join(problems[:10]))
            try:
                data = free_json_call(self.db, business, system=system, prompt=prompt, max_tokens=max_tokens)
                return parse(data)
            except _Invalid as exc:
                problems = exc.args[0]
            except UnreadableReplyError as exc:
                problems = [exc.message]
        raise ValidationError("Naskah tidak lolos pemeriksaan: " + "; ".join(problems[:5]))

    def _ask_research(self, business):
        """The re-asking call for the reference search; the finder's ValueError is a fixable reply."""

        def ask(build_prompt, parse):
            def checked(data):
                try:
                    return parse(data if isinstance(data, dict) else {})
                except ValueError as exc:
                    raise _Invalid([str(exc)]) from exc

            return self._ask(business, build_prompt, checked, max_tokens=4000, system=RESEARCH_SYSTEM)

        return ask

    # ------------------------------------------------------------ outline

    def _parse_outline(self, data: dict, count: int, extra_forbidden=()) -> dict:
        problems: list[str] = []
        if not isinstance(data, dict):
            raise _Invalid(["balasan harus berupa objek JSON"])
        raw_parts = data.get("parts")
        parts: list[dict] = []
        if not isinstance(raw_parts, list) or len(raw_parts) < 3:
            problems.append(f"harus ada bagian {OPENING}, bagian cerita, dan {CLOSING}")
        else:
            for entry in raw_parts:
                shots = entry.get("shots") if isinstance(entry, dict) else None
                if not isinstance(shots, int) or isinstance(shots, bool) or shots < 1:
                    problems.append("setiap bagian harus punya jumlah adegan (angka bulat positif)")
                    break
                parts.append(
                    {
                        "title": _text(entry.get("title"), 200),
                        "shots": shots,
                        "summary": _text(entry.get("summary")),
                        "source_ref": _text(entry.get("source_ref"), 300),
                        "frame": False,
                    }
                )
            if not problems:
                parts = self._split_parts(parts)
        if parts and not problems:
            first, last = parts[0], parts[-1]
            if first["title"].lower() != OPENING.lower() or first["shots"] != FRAME_SHOTS:
                problems.append(f'bagian pertama harus "{OPENING}" dengan {FRAME_SHOTS} adegan')
            if last["title"].lower() != CLOSING.lower() or last["shots"] != FRAME_SHOTS:
                problems.append(f'bagian terakhir harus "{CLOSING}" dengan {FRAME_SHOTS} adegan')
            if sum(p["shots"] for p in parts) != count:
                problems.append(f"jumlah adegan semua bagian {sum(p['shots'] for p in parts)}, harus {count}")
        if problems:
            raise _Invalid(problems)
        parts[0].update(title=OPENING, frame=True)
        parts[-1].update(title=CLOSING, frame=True)

        characters: list[dict] = []
        raw_characters = data.get("characters") or []
        if not isinstance(raw_characters, list):
            raise _Invalid(["'characters' harus berupa daftar"])
        banned: list[str] = []
        empty: list[str] = []
        for entry in raw_characters:
            if not isinstance(entry, dict):
                continue
            key = _text(entry.get("key")).upper()
            if not _KEY_RE.match(key) or key in {"UMAR", "KAKEK"}:
                continue
            name = _text(entry.get("name"), 120) or key.title()
            description = _text(entry.get("description"))
            if not description:
                empty.append(f"tokoh {key} harus punya deskripsi (rupa, bahasa Inggris)")
                continue
            hits = forbidden_terms_in(f"{key} {name} {description}", extra_forbidden)
            if hits:
                banned.append(f"tokoh {key} memuat '{hits[0]}' yang tidak boleh tampil di layar")
                continue
            characters.append({"key": key, "name": name, "description": description})
        if banned or empty:
            raise _Invalid([*banned, *empty])
        return {
            "title": _text(data.get("title"), 300),
            "lesson": _text(data.get("lesson"), 500),
            "characters": characters,
            "parts": parts,
        }

    @staticmethod
    def _split_parts(parts: list[dict]) -> list[dict]:
        """Cut any part larger than MAX_PART_SHOTS into near-equal chunks that keep its summary and source."""
        out: list[dict] = []
        for part in parts:
            total = part["shots"]
            if total <= MAX_PART_SHOTS:
                out.append(part)
                continue
            chunks = math.ceil(total / MAX_PART_SHOTS)
            base, extra = divmod(total, chunks)
            for index in range(chunks):
                out.append({**part, "shots": base + (1 if index < extra else 0)})
        return out

    def _context(self, series: FilmSeries, item: FilmPlanItem, characters: list[FilmCharacter]) -> str:
        forbidden = ", ".join(sorted({*FORBIDDEN_ON_SCREEN, *[str(x) for x in (series.extra_forbidden or [])]}))
        cast = "\n".join(f"- {c.key} ({c.kind}): {c.name}; {c.description}" for c in characters)
        events = "; ".join(item.key_events or [])
        return (
            f"Series: {series.title}. Style: {series.style}.\n"
            f"Series notes from the owner: {series.rules_note or '(none)'}\n\n"
            f"{CONTENT_RULES}\n"
            f"- Names that must never appear on screen or speak: {forbidden}.\n"
            "- NEVER put any prophet (Muhammad ﷺ, Ibrahim, Ismail, ...), any prophet's wife or close family, "
            "Ahlul Bait, or the Prophet's ﷺ parents on screen or give them dialogue; tell their words only in "
            "narration (e.g. 'Rasulullah ﷺ bersabda...', 'Nabi Ibrahim berdoa...'); show their stories through "
            "landscapes, objects, animals and ordinary faceless people.\n\n"
            "FORMAT RULES:\n"
            "- Audience: children (Indonesian). Dialogue and narration are in simple Indonesian; "
            f"dialogue at most {MAX_DIALOGUE_WORDS} words, narration at most {MAX_NARRATION_WORDS} words per shot.\n"
            f"- Every shot is exactly {SHOT_SECONDS} seconds; `actions` are English, contiguous and split over "
            f"0-{SHOT_SECONDS} seconds (from/to integers).\n"
            f"- Mark any claim without a source with {MISSING_REF}.\n\n"
            f"Episode source book: {item.source_book}\n"
            f"Episode: {item.position}. {item.title} (era: {item.era})\n"
            f"Summary: {item.summary}\nKey events: {events}\n"
            f"{refs_block(self._refs)}\n"
            f"CHARACTERS (use these keys):\n{cast}\n"
        )

    def _earlier(self, item: FilmPlanItem) -> str:
        items = list(
            self.db.scalars(
                select(FilmPlanItem)
                .where(FilmPlanItem.series_id == item.series_id, FilmPlanItem.position < item.position)
                .order_by(FilmPlanItem.position)
            )
        )
        lines = []
        for earlier in items:
            episode = self.db.get(FilmEpisode, earlier.episode_id) if earlier.episode_id else None
            if episode and episode.status in APPROVED_STATES and episode.lesson:
                title = episode.title or earlier.title
                lines.append(f"{earlier.position}. {title} - {earlier.summary} Lesson: {episode.lesson}")
            else:
                lines.append(f"{earlier.position}. {earlier.title} - {earlier.summary}")
        return "\n".join(lines)

    def _outline_prompt(self, series, item, characters, count: int, problem: str) -> str:
        earlier = self._earlier(item)
        recall = (
            f"EARLIER EPISODES (keep the story continuous):\n{earlier}\n"
            "In the opening frame, Kakek recalls the previous episode before starting this one.\n"
            if earlier
            else "This is the first episode: Umar asks, Kakek starts telling the story.\n"
        )
        text = (
            "Write the OUTLINE of one 5-minute episode.\n\n"
            + self._context(series, item, characters)
            + "\n"
            + recall
            + f"\nThe episode has exactly {count} shots in total. Structure: the FIRST part is "
            f'{{"title": "{OPENING}", "shots": {FRAME_SHOTS}}} (frame story: Umar asks, Kakek begins), then '
            f'story parts, and the LAST part is {{"title": "{CLOSING}", "shots": {FRAME_SHOTS}}} '
            "(frame story: Kakek gives the lesson, Umar responds). The `shots` of all parts must add up to "
            f"{count}.\n"
            'Reply with JSON: {"title": str, "lesson": str (one sentence, Indonesian), '
            '"characters": [{"key": UPPER_SNAKE, "name": str, "description": English look, faceless}] '
            "(only NEW story characters; reuse existing keys, do not redefine them), "
            '"parts": [{"title": str, "shots": int, "summary": str, "source_ref": str}]}.\n'
        )
        if problem:
            text += f"\nYour previous reply was rejected: {problem}. Fix these and answer again.\n"
        return text

    # ------------------------------------------------------------ parts

    def _part_prompt(self, series, item, characters, outline, part, first: int, count: int, problem: str) -> str:
        last = first + part["shots"] - 1
        plan = "\n".join(
            f"- {p['title']} ({p['shots']} shots): {p['summary']}" for p in outline["parts"]
        )
        kind = (
            "FRAME story part: only UMAR and KAKEK, in the present-day house; no past characters."
            if part["frame"]
            else "STORY part: past scenes only; UMAR and KAKEK must NOT appear."
        )
        if part["frame"] and part["title"] == OPENING:
            kind += " Umar asks, Kakek starts telling" + (
                " (after recalling the previous episode)." if self._earlier(item) else "."
            )
        elif part["frame"]:
            kind += f" Kakek gives the lesson: {outline['lesson']}; Umar responds."
        text = (
            f"Write the shots {first} to {last} of the episode (part: {part['title']}).\n\n"
            + self._context(series, item, characters)
            + f"\nEpisode title: {outline['title']}; lesson: {outline['lesson']}\n"
            f"Episode outline ({count} shots):\n{plan}\n\n"
            f"This part: {part['title']} - {part['summary']} (source: {part['source_ref'] or item.source_book})\n"
            f"{kind}\n"
            f"Write exactly {part['shots']} shots numbered {first} to {last}.\n"
            'Reply with JSON: {"shots": [{"number": int, "location": str, "characters": [KEY], '
            '"start_frame": str (English, the first frame), "camera": str, '
            '"actions": [{"from": int, "to": int, "text": str (English)}], '
            '"dialogue": {"speaker": KEY, "tone": str, "line": str (Indonesian)} or null, '
            '"narration": str (Indonesian, may be empty), "ambience": str, "source_ref": str}]}.\n'
        )
        if problem:
            text += f"\nYour previous reply was rejected: {problem}. Fix these and answer again.\n"
        return text

    def _parse_part(self, data: dict, known: dict, series: FilmSeries, part: dict, first: int) -> list[dict]:
        raw = data.get("shots") if isinstance(data, dict) else None
        if not isinstance(raw, list):
            raise _Invalid(["balasan harus berisi daftar 'shots'"])
        problems = validate_shots(
            raw,
            known,
            first_number=first,
            count=part["shots"],
            frame=part["frame"],
            extra_forbidden=series.extra_forbidden or [],
        )
        if self._refs is not None and not part["frame"]:
            for shot in (s for s in raw if isinstance(s, dict)):
                problem = source_problem(_text(shot.get("source_ref")), self._refs)
                if problem:
                    problems.append(f"adegan {shot.get('number')}: {problem}")
        if problems:
            raise _Invalid(problems)
        rows = []
        for shot in raw:
            number = shot["number"]
            rows.append(
                {
                    "number": number,
                    "start_seconds": (number - 1) * SHOT_SECONDS,
                    "part_title": part["title"],
                    "location": _text(shot.get("location"), 500),
                    "characters": list(shot["characters"]),
                    "start_frame": _text(shot.get("start_frame")),
                    "camera": _text(shot.get("camera"), 500),
                    "actions": [
                        {"from": a["from"], "to": a["to"], "text": a["text"].strip()} for a in shot["actions"]
                    ],
                    "dialogue": (
                        {
                            "speaker": shot["dialogue"]["speaker"],
                            "tone": shot["dialogue"]["tone"].strip(),
                            "line": shot["dialogue"]["line"].strip(),
                        }
                        if isinstance(shot.get("dialogue"), dict)
                        else None
                    ),
                    "narration": _text(shot.get("narration")),
                    "ambience": _text(shot.get("ambience"), 500),
                    "source_ref": _text(shot.get("source_ref"), 300),
                }
            )
        return rows
