"""Writes the ordered episode plan: one continuous story from Prophet Ibrahim to the Prophet's passing."""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFoundError, ValidationError
from app.models.base import utcnow
from app.models.business import Business
from app.models.film import FilmPlanItem, FilmSeries
from app.services.film_llm import UnreadableReplyError, free_json_call
from app.services.film_rules import AUTHENTIC_REPORTS, FORBIDDEN_ON_SCREEN

log = logging.getLogger(__name__)

MIN_ITEMS = 40
MAX_ITEMS = 70
MAX_REASKS = 2
SOURCE_BEFORE_BIRTH = "Al-Qur'an; Qashashul Anbiya (Ibnu Katsir)"
SOURCE_FROM_BIRTH = "Ar-Rahiq Al-Makhtum"

SYSTEM = (
    "You are the story editor of a children's 3D animated film series about the Sirah. "
    "Reply with one JSON object only."
)


def build_prompt(series: FilmSeries, problem: str = "") -> str:
    forbidden = ", ".join(sorted({*FORBIDDEN_ON_SCREEN, *[str(x) for x in (series.extra_forbidden or [])]}))
    text = (
        f"Series: {series.title}\n"
        "Plan the episodes of ONE continuous, chronological story for children (Indonesian audience), "
        "told in order from Prophet Ibrahim to the passing of the Prophet Muhammad (peace be upon him).\n"
        "The story starts with Prophet Ibrahim (arguing against his people's idols and stars, Hajar and Ismail in the valley, "
        "Zamzam, building the Ka'bah), then Ismail's descendants down to Quraisy, Abdul Muthalib, "
        "the Year of the Elephant, the Prophet's birth, and so on through the whole Sirah "
        "until his passing.\n"
        f"Give between {MIN_ITEMS} and {MAX_ITEMS} episodes. Each episode must fit a 5-minute film "
        "(a few key events, not a whole era). Do not invent events: only what the sources report.\n"
        "Sources: for episodes before the Prophet's birth, source_book is exactly "
        f"\"{SOURCE_BEFORE_BIRTH}\"; from his birth on, source_book is exactly \"{SOURCE_FROM_BIRTH}\".\n"
        "Rules the later scripts must follow (keep episodes compatible): nobody on screen has a face; "
        f"these never appear on screen or speak (narration may mention them): {forbidden}. "
        "War is shown only from a first-person view, without blood.\n"
        f"{AUTHENTIC_REPORTS}\n"
        "Write title, era, summary and key_events in Indonesian.\n"
        'Reply as JSON: {"items": [{"title": "...", "era": "...", "summary": "...", '
        '"key_events": ["..."], "source_book": "..."}]}'
    )
    if problem:
        text += f"\n\nYour previous answer was rejected: {problem} Fix this and answer again in full."
    return text


def parse_items(data: dict) -> list[dict]:
    raw = data.get("items")
    if not isinstance(raw, list):
        raise ValidationError("Balasan tidak berisi daftar 'items'.")
    items: list[dict] = []
    for entry in raw:
        if not isinstance(entry, dict) or not str(entry.get("title") or "").strip():
            raise ValidationError("Ada item tanpa judul.")
        events = entry.get("key_events")
        items.append(
            {
                "title": str(entry["title"]).strip()[:300],
                "era": str(entry.get("era") or "").strip()[:120],
                "summary": str(entry.get("summary") or "").strip(),
                "key_events": [str(e).strip() for e in events if str(e).strip()] if isinstance(events, list) else [],
                "source_book": str(entry.get("source_book") or "").strip()[:300],
            }
        )
    if not MIN_ITEMS <= len(items) <= MAX_ITEMS:
        raise ValidationError(f"Jumlah episode {len(items)}; harus {MIN_ITEMS} sampai {MAX_ITEMS}.")
    return items


class FilmPlanWriter:
    def __init__(self, db: Session):
        self.db = db

    def write(self, series_id: uuid.UUID) -> FilmSeries:
        series = self.db.get(FilmSeries, series_id)
        if not series:
            raise NotFoundError("Film series not found.")
        existing = list(self.db.scalars(select(FilmPlanItem).where(FilmPlanItem.series_id == series.id)))
        if any(item.episode_id for item in existing):
            raise ValidationError("Daftar episode sudah dipakai; sunting per item saja.")
        business = self.db.get(Business, series.business_id)
        series.plan_status = "drafting"
        series.plan_error = ""
        series.draft_started_at = utcnow()
        self.db.commit()

        problem = ""
        items: list[dict] | None = None
        try:
            for _ in range(MAX_REASKS + 1):
                try:
                    data = free_json_call(
                        self.db, business, system=SYSTEM, prompt=build_prompt(series, problem), max_tokens=16000
                    )
                    items = parse_items(data)
                    break
                except (UnreadableReplyError, ValidationError) as exc:
                    if isinstance(exc, ValidationError) and not isinstance(exc, UnreadableReplyError)                             and exc.message.startswith("Model gratis"):
                        raise
                    problem = exc.message
            if items is None:
                return self._fail(series.id, problem)
        except AppError as exc:  # busy, not configured, budget...
            return self._fail(series.id, exc.message)
        except Exception as exc:  # noqa: BLE001
            log.exception("Film plan writer failed")
            return self._fail(series.id, f"Gagal menulis daftar episode: {exc}")

        self.db.execute(delete(FilmPlanItem).where(FilmPlanItem.series_id == series.id))
        for position, item in enumerate(items, start=1):
            self.db.add(FilmPlanItem(series_id=series.id, position=position, **item))
        series.plan_status = "needs_approval"
        series.plan_error = ""
        self.db.commit()
        self.db.refresh(series)
        return series

    def _fail(self, series_id: uuid.UUID, error: str) -> FilmSeries:
        self.db.rollback()
        series = self.db.get(FilmSeries, series_id)
        series.plan_status = "draft_failed"
        series.plan_error = (error or "")[:1000]
        self.db.commit()
        self.db.refresh(series)
        return series
