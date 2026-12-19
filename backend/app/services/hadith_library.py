"""The open hadith and Qur'an library (fawazahmed0/hadith-api and quran-api): import, search, grade filter.

Run once on the server to fill it:  python -m app.services.hadith_library
"""
from __future__ import annotations

import json
import logging
import re
import urllib.request
from collections.abc import Callable

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.film import HadithText

log = logging.getLogger(__name__)

HADITH_CDN = "https://cdn.jsdelivr.net/gh/fawazahmed0/hadith-api@1/editions/{edition}.json"
QURAN_CDN = "https://cdn.jsdelivr.net/gh/fawazahmed0/quran-api@1/editions/{edition}.json"
QURAN_ARABIC = "ara-quransimple"
QURAN_INDONESIAN = "ind-kingfahdcomplex"  # Terjemahan Mujamma' Raja Fahd

COLLECTIONS: dict[str, str] = {
    "bukhari": "Shahih Al-Bukhari",
    "muslim": "Shahih Muslim",
    "abudawud": "Sunan Abu Dawud",
    "tirmidhi": "Sunan At-Tirmidzi",
    "nasai": "Sunan An-Nasa'i",
    "ibnmajah": "Sunan Ibnu Majah",
    "quran": "Al-Qur'an",
}
SAHIHAYN = {"bukhari", "muslim"}
_WEAK = ("daif", "da'if", "dhaif", "mawdu", "maudu", "munkar", "shadh", "syadz", "matruk", "batil")

_MARKS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_NOT_LETTER = re.compile(r"[^ء-ي0-9 ]+")


def normalize_arabic(text: str) -> str:
    """Arabic without vowel marks, tatweel and punctuation; alef, ya and ta marbuta forms unified."""
    text = _MARKS.sub("", text or "")
    text = re.sub("[إأآٱ]", "ا", text).replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    text = _NOT_LETTER.sub(" ", text)
    return " ".join(text.split())


def grade_is_accepted(collection: str, grade: str) -> bool:
    """Bukhari, Muslim and the Qur'an always; a Sunan hadith only when Al-Albani graded it sahih or hasan."""
    if collection in SAHIHAYN or collection == "quran":
        return True
    low = (grade or "").lower()
    if not low or any(word in low for word in _WEAK):
        return False
    return "sahih" in low or "hasan" in low


def label(collection: str, number: str) -> str:
    if collection == "quran":
        return f"QS {number}"
    return f"{COLLECTIONS.get(collection, collection)} no. {number}"


def is_empty(db: Session) -> bool:
    return not db.scalar(select(func.count()).select_from(HadithText))


def search(db: Session, arabic: str = "", keywords: list[str] | None = None, limit: int = 6) -> list[HadithText]:
    """Accepted hadiths whose Arabic holds the phrase, or whose Indonesian holds every keyword."""
    found: dict[int, HadithText] = {}
    phrase = normalize_arabic(arabic)
    base = select(HadithText).where(HadithText.collection != "quran").order_by(HadithText.id)
    if len(phrase) >= 6:
        for row in db.scalars(base.where(HadithText.arabic_plain.contains(phrase)).limit(limit * 4)):
            found.setdefault(row.id, row)
    words = [w.strip() for w in (keywords or []) if isinstance(w, str) and len(w.strip()) >= 3][:4]
    if len(words) >= 2:
        query = base
        for word in words:
            query = query.where(HadithText.indonesian.ilike(f"%{word}%"))
        for row in db.scalars(query.limit(limit * 4)):
            found.setdefault(row.id, row)
    accepted = [row for row in found.values() if grade_is_accepted(row.collection, row.grade)]
    return accepted[:limit]


def verses(db: Session, surah: int, first: int, last: int) -> list[HadithText]:
    if not (1 <= surah <= 114 and 1 <= first <= last and last - first < 10):
        return []
    numbers = [f"{surah}:{v}" for v in range(first, last + 1)]
    rows = {r.number: r for r in db.scalars(select(HadithText).where(
        HadithText.collection == "quran", HadithText.number.in_(numbers)))}
    return [rows[n] for n in numbers if n in rows]


# ---------------------------------------------------------------- import


def _download(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "karyawan-ai"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read().decode("utf-8"))


def _number(value) -> str:
    text = str(value)
    return text[:-2] if text.endswith(".0") else text


def _albani(grades) -> str:
    for grade in grades or []:
        if isinstance(grade, dict) and "albani" in str(grade.get("name", "")).lower():
            return str(grade.get("grade", ""))[:100]
    return ""


def import_all(db: Session, download: Callable[[str], dict] = _download) -> dict[str, int]:
    """Replace the library with a fresh copy. Returns rows per collection."""
    counts: dict[str, int] = {}
    for collection in [c for c in COLLECTIONS if c != "quran"]:
        arabic = download(HADITH_CDN.format(edition=f"ara-{collection}"))
        indonesian = download(HADITH_CDN.format(edition=f"ind-{collection}"))
        sections = (arabic.get("metadata") or {}).get("sections") or {}
        ind_by_number = {_number(h["hadithnumber"]): h for h in indonesian.get("hadiths", [])}
        db.execute(delete(HadithText).where(HadithText.collection == collection))
        rows = []
        for hadith in arabic.get("hadiths", []):
            number = _number(hadith["hadithnumber"])
            text = (hadith.get("text") or "").strip()
            ind = ind_by_number.get(number) or {}
            if not text and not (ind.get("text") or "").strip():
                continue
            book = sections.get(str((hadith.get("reference") or {}).get("book", "")), "")
            rows.append(
                HadithText(
                    collection=collection,
                    number=number,
                    book=str(book)[:300],
                    arabic=text,
                    arabic_plain=normalize_arabic(text),
                    indonesian=(ind.get("text") or "").strip(),
                    grade=_albani(ind.get("grades") or hadith.get("grades")),
                )
            )
        db.add_all(rows)
        db.commit()
        counts[collection] = len(rows)
        log.info("hadith library: %s %d", collection, len(rows))

    arabic = download(QURAN_CDN.format(edition=QURAN_ARABIC))["quran"]
    indonesian = {(v["chapter"], v["verse"]): v["text"] for v in download(QURAN_CDN.format(edition=QURAN_INDONESIAN))["quran"]}
    db.execute(delete(HadithText).where(HadithText.collection == "quran"))
    db.add_all(
        HadithText(
            collection="quran",
            number=f"{v['chapter']}:{v['verse']}",
            book=f"Surah {v['chapter']}",
            arabic=v["text"],
            arabic_plain=normalize_arabic(v["text"]),
            indonesian=indonesian.get((v["chapter"], v["verse"]), ""),
        )
        for v in arabic
    )
    db.commit()
    counts["quran"] = len(arabic)
    return counts


if __name__ == "__main__":  # pragma: no cover
    from app.core.database import SessionLocal

    logging.basicConfig(level=logging.INFO)
    session = SessionLocal()
    try:
        print(import_all(session))
    finally:
        session.close()
