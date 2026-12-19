"""The fact checker: reviews a fresh script, has the writer fix it (up to N rounds), approves it when it passes."""
from __future__ import annotations

import logging
import re
import uuid
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError
from app.models.business import Business
from app.models.film import FilmEpisode, FilmSeries, FilmShot
from app.services.film_rules import MISSING_REF, has_missing_reference

log = logging.getLogger(__name__)

MAX_NOTES_PER_ROUND = 10
SIMILAR = 0.85
REVIEWER_ROLE = "fact_checker"
REVIEW_SYSTEM = (
    "You are the fact checker of a children's animated Sirah series that follows the salaf way: only the Qur'an "
    "and sahih or hasan reports. You review scripts strictly but fairly. Reply with one JSON object only."
)
CRITERIA = """Check the whole script for REAL problems only (not style preferences). Each problem has a severity.

MAJOR (the script cannot be published with it):
1. A claim, event, detail or quote that the cited references (source_ref keys) do not support, or a weak (dha'if) story.
2. Any aqidah problem (e.g. a prophet doubting Allah), anything disrespectful, or a prophet/his family shown or voiced.
3. Words of a prophet or anyone else read without saying who speaks (e.g. narration quoting Ibrahim must say "Nabi Ibrahim berkata ...").
4. Something shown or said that did not exist yet at that time (e.g. the Ka'bah building before Nabi Ibrahim and Ismail built it, QS 2:127; Makkah town before people settled there).
5. No real story: most narrated shots only restate the same verse or give advice, while the central events of the references (who did what, who said what, in order) are left out.

MINOR (should be fixed, but does not block publishing):
6. The SAME event or the SAME part of a verse told twice, also in other words (e.g. two shots both saying they were left "atas perintah Allah", or two shots both asking for "rezeki buah-buahan").
7. Filler narration that says nothing concrete, e.g. more than two shots in a row of advice about tawakal or ketenangan without any event.
8. Language that is not simple, kind Indonesian for children.

NOT problems (do not report these):
- A short explanation of meaning taken from salaf tafsir (Ibnu Katsir, As-Sa'di, Ath-Thabari), such as saying Nabi Ibrahim spoke "untuk menegakkan hujjah" to his people, as long as it adds no new event.
- Consecutive steps of a Qur'anic sequence (he saw the moon rise, then he said "this is my Lord", then it set) are a story moving forward, not repetition.

For each problem give the shot number, the severity ("major" or "minor") and a short Indonesian note saying exactly what to change."""


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", (text or "").lower()).split())


def duplicate_problems(shots: list[FilmShot]) -> dict[int, tuple[str, str]]:
    """Later shots whose narration nearly repeats an earlier shot's (short frame dialogue may repeat). Minor."""
    seen: list[tuple[int, str]] = []
    problems: dict[int, tuple[str, str]] = {}
    for shot in shots:
        text = _plain(shot.narration)
        if len(text) < 15:
            continue
        for number, earlier in seen:
            if SequenceMatcher(None, earlier, text).ratio() >= SIMILAR:
                problems[shot.number] = ("minor", (
                    f"Isi adegan ini mengulang adegan {number}. Ganti dengan isi baru yang melanjutkan cerita, "
                    "atau jadikan adegan visual tanpa narasi."
                ))
                break
        seen.append((shot.number, text))
    return problems


def missing_reference_problems(shots: list[FilmShot]) -> dict[int, tuple[str, str]]:
    return {
        s.number: ("major",
                   f"Masih ada {MISSING_REF}. Hapus klaim yang tidak didukung rujukan atau ganti dengan isi dari rujukan.")
        for s in shots
        if has_missing_reference([s])
    }


def review_prompt(episode: FilmEpisode, shots: list[FilmShot], problem: str = "") -> str:
    lines = []
    for s in shots:
        dialogue = s.dialogue if isinstance(s.dialogue, dict) else None
        said = f' | dialogue {dialogue.get("speaker")}: "{dialogue.get("line")}"' if dialogue else ""
        narration = f' | narration: "{s.narration}"' if (s.narration or "").strip() else ""
        lines.append(f"{s.number} [{s.part_title}] src {s.source_ref}{said}{narration} | scene: {s.location}")
    refs = []
    for ref in episode.refs or []:
        body = ref.get("indonesian") or ref.get("arabic") or ""
        refs.append(f"{ref.get('key')} - {ref.get('label')}: {ref.get('summary', '')}\n   Text: {body[:600]}")
    text = (
        f"Episode {episode.number}: {episode.title}. Lesson: {episode.lesson}\n"
        "Shots 1-2 and the last 2 are the present-day frame story (Umar and Kakek); the rest is the story.\n\n"
        "REFERENCES:\n" + ("\n".join(refs) or "(none)") + "\n\nSCRIPT:\n" + "\n".join(lines) + "\n\n" + CRITERIA
        + '\nReply as JSON: {"problems": [{"shot": int, "severity": "major"|"minor", "note": str}]}. '
        "An empty list means the script is ready."
    )
    if problem:
        text += f"\n\nYour previous reply was rejected: {problem}. Answer again."
    return text


MAJOR, MINOR = "major", "minor"
Problems = dict[int, tuple[str, str]]  # shot -> (severity, note)


def _add(problems: Problems, shot: int, severity: str, note: str) -> None:
    if shot in problems:
        old_severity, old_note = problems[shot]
        severity = MAJOR if MAJOR in (severity, old_severity) else MINOR
        note = f"{old_note} {note}"
    problems[shot] = (severity, note)


def merge(*groups: Problems) -> Problems:
    merged: Problems = {}
    for group in groups:
        for shot, (severity, note) in group.items():
            _add(merged, shot, severity, note)
    return merged


def major_only(problems: Problems) -> Problems:
    return {shot: p for shot, p in problems.items() if p[0] == MAJOR}


def parse_review(data: dict, numbers: set[int]) -> Problems:
    raw = data.get("problems") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        raise ValueError("balasan harus berisi daftar 'problems'")
    notes: Problems = {}
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        shot, note = entry.get("shot"), str(entry.get("note") or "").strip()
        if not isinstance(shot, int) or isinstance(shot, bool) or shot not in numbers:
            raise ValueError(f"nomor adegan tidak ada: {shot}")
        severity = MINOR if str(entry.get("severity") or "").strip().lower() == MINOR else MAJOR
        if note:
            _add(notes, shot, severity, note)
    return notes


class FilmScriptReviewer:
    def __init__(self, db: Session):
        self.db = db

    def _event(self, business_id: uuid.UUID, kind: str, title: str, **extra) -> None:
        from app.services.agent_registry import resolve_agent
        from app.services.office_events import record_office_event

        try:
            agent = resolve_agent(self.db, business_id, REVIEWER_ROLE)
            if agent:
                record_office_event(self.db, business_id, f"agent.task.{kind}", agent_id=agent.id,
                                    payload={"title": title, "task_type": "review", **extra})
        except Exception:
            log.exception("Film review office event failed")
            self.db.rollback()

    def _shots(self, episode_id: uuid.UUID) -> list[FilmShot]:
        return list(self.db.scalars(
            select(FilmShot).where(FilmShot.episode_id == episode_id).order_by(FilmShot.number)))

    def _model_problems(self, business: Business, episode: FilmEpisode, shots: list[FilmShot]) -> Problems:
        from app.services.film_script import FilmScriptWriter, _Invalid

        numbers = {s.number for s in shots}

        def parse(data):
            try:
                return parse_review(data, numbers)
            except ValueError as exc:
                raise _Invalid([str(exc)]) from exc

        return FilmScriptWriter(self.db)._ask(
            business, lambda problem: review_prompt(episode, shots, problem), parse,
            max_tokens=3000, system=REVIEW_SYSTEM,
        )

    def run(self, episode_id: uuid.UUID) -> str:
        """approved | needs_owner | skipped"""
        from app.services.film_service import FilmService

        episode = self.db.get(FilmEpisode, episode_id)
        series = self.db.get(FilmSeries, episode.series_id) if episode else None
        if not settings.film_auto_review or not episode or not series or not series.auto_approve:
            return "skipped"
        if episode.status != "needs_approval":
            return "skipped"
        business = self.db.get(Business, episode.business_id)
        service = FilmService(self.db)
        label = f"Episode {episode.number}: {episode.title}"
        remaining: Problems = {}
        reason = ""
        rounds = max(1, settings.film_review_rounds)
        for round_number in range(1, rounds + 1):
            self._event(episode.business_id, "started", f"Memeriksa naskah {label} (putaran {round_number})")
            shots = self._shots(episode.id)
            try:
                found = self._model_problems(business, episode, shots)
            except AppError as exc:
                reason = f"Pemeriksa tidak bisa membaca naskah: {exc.message}"
                break
            remaining = merge(found, missing_reference_problems(shots), duplicate_problems(shots))
            # Minor notes are fixed while rounds remain; in the last round only major ones block approval.
            if not remaining or (round_number == rounds and not major_only(remaining)):
                try:
                    service.approve_episode(episode, None, write_next=False)
                except AppError as exc:
                    reason = exc.message
                    break
                self._event(episode.business_id, "completed", f"Naskah {label} lolos pemeriksaan")
                self._notify_approved(episode, round_number, remaining)
                service._write_next_after(episode)  # after the notice, so Telegram reads in order
                return "approved"
            if round_number == rounds:
                break
            ordered = sorted(remaining.items(), key=lambda item: (item[1][0] != MAJOR, item[0]))
            notes = {shot: note for shot, (_, note) in ordered[:MAX_NOTES_PER_ROUND]}
            try:
                service.reject_episode(episode, None, notes)
            except AppError as exc:
                reason = f"Penulis gagal memperbaiki: {exc.message}"
                break
            self.db.refresh(episode)
        self._event(episode.business_id, "failed", f"Naskah {label} belum lolos", error=reason[:300])
        self._notify_owner_needed(episode, remaining, reason)
        return "needs_owner"

    def _notify_approved(self, episode: FilmEpisode, rounds: int, minor: Problems | None = None) -> None:
        from app.services.film_reminders import notify_owner

        refs = ", ".join(r.get("label", "") for r in (episode.refs or [])) or "-"
        light = ""
        if minor:
            light = "Catatan ringan yang tersisa (tidak menghalangi):\n" + "\n".join(
                f"- Adegan {n}: {note[:150]}" for n, (_, note) in sorted(minor.items())[:5]) + "\n"
        notify_owner(self.db, episode.business_id, (
            f"✅ Naskah Episode {episode.number}: {episode.title} lolos pemeriksaan otomatis "
            f"({rounds} putaran) dan sudah disetujui. Prompt Flow siap.\n"
            f"Pelajaran: {episode.lesson}\nRujukan: {refs}\n{light}"
            "Ustadz tetap bisa memeriksanya di halaman Film Sirah."
        ))

    def _notify_owner_needed(self, episode: FilmEpisode, remaining: Problems, reason: str) -> None:
        from app.services.film_reminders import notify_owner

        ordered = sorted(remaining.items(), key=lambda item: (item[1][0] != MAJOR, item[0]))
        notes = "\n".join(
            f"- Adegan {n}{' (berat)' if sev == MAJOR else ''}: {t[:150]}" for n, (sev, t) in ordered[:5])
        why = reason or "Masih ada catatan setelah pemeriksaan berulang."
        notify_owner(self.db, episode.business_id, (
            f"⚠️ Naskah Episode {episode.number}: {episode.title} belum lolos pemeriksaan otomatis. {why}\n"
            f"{notes}\nSilakan tinjau dan setujui sendiri di halaman Film Sirah."
        ))


def review_after_writing(db: Session, episode_id: uuid.UUID) -> None:
    """Hook run right after a script is written. Never raises."""
    try:
        FilmScriptReviewer(db).run(episode_id)
    except Exception:  # noqa: BLE001 - the script stays waiting for the owner
        log.exception("Film script review failed")
        db.rollback()
