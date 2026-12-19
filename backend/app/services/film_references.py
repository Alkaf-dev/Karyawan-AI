"""Find the verified texts (hadith and Qur'an) an episode's script may cite.

The model only proposes where to look; every text comes from the library, so a made-up hadith or a wrong
number can never reach the script. Sunan hadiths not graded sahih or hasan by Al-Albani are dropped.
"""
from __future__ import annotations

import re
from collections.abc import Callable

from sqlalchemy.orm import Session

from app.models.film import FilmPlanItem, HadithText
from app.services import hadith_library as library

MAX_QUERIES = 8
MAX_CANDIDATES = 30
MAX_REFS = 10
CANDIDATE_CHARS = 900
REF_KEY = re.compile(r"\bR(\d{1,2})\b")

SYSTEM = (
    "You are a careful researcher of the Sirah for a series that follows the salaf way: only the Qur'an and "
    "sahih or hasan hadith. Reply with one JSON object only."
)


def _episode(item: FilmPlanItem) -> str:
    events = "; ".join(item.key_events or [])
    return (
        f"Episode {item.position}: {item.title} (era: {item.era})\n"
        f"Summary: {item.summary}\nKey events: {events}\nPlan source: {item.source_book}\n"
    )


def search_prompt(item: FilmPlanItem, problem: str = "") -> str:
    text = (
        "Find where the events of this children's Sirah episode are reported in the Qur'an and in the "
        "hadith collections (Al-Bukhari, Muslim, Abu Dawud, At-Tirmidzi, An-Nasa'i, Ibnu Majah).\n\n"
        + _episode(item)
        + "\nFor each hadith you know reports one of these events, give a short phrase of 3 to 7 CONSECUTIVE "
        "words copied exactly from its Arabic matn (the words of the report, not the chain of narrators), and "
        "2 to 4 Indonesian keywords likely found in its Indonesian translation. Do not give hadith numbers.\n"
        "For the Qur'an, give the surah number and the verse range (at most 5 verses).\n"
        f"At most {MAX_QUERIES} hadith and 4 Qur'an passages. If you know none, give empty lists.\n"
        'Reply as JSON: {"hadith": [{"event": str, "arabic": str, "keywords": [str]}], '
        '"quran": [{"event": str, "surah": int, "from": int, "to": int}]}'
    )
    if problem:
        text += f"\n\nYour previous reply was rejected: {problem}. Answer again."
    return text


def pick_prompt(item: FilmPlanItem, candidates: list[dict], problem: str = "") -> str:
    blocks = []
    for c in candidates:
        body = c["indonesian"] or c["arabic"]
        if len(body) > CANDIDATE_CHARS:
            body = body[:CANDIDATE_CHARS] + " ..."
        grade = f" [Al-Albani: {c['grade']}]" if c["grade"] else ""
        blocks.append(f"{c['id']} - {c['label']}{grade}\n{body}")
    text = (
        "Below are verified texts found in the hadith and Qur'an library. Pick ONLY those that truly report "
        "an event of this episode (not merely sharing a word). For each, write one Indonesian sentence that "
        "says what the text reports, faithfully, adding nothing.\n\n"
        + _episode(item)
        + "\nTEXTS:\n"
        + "\n\n".join(blocks)
        + f"\n\nPick at most {MAX_REFS}, in story order.\n"
        'Reply as JSON: {"picked": [{"id": str, "event": str, "summary": str}]}'
    )
    if problem:
        text += f"\n\nYour previous reply was rejected: {problem}. Answer again."
    return text


def _int(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _candidate(cid: str, rows: list[HadithText], search_text: str) -> dict:
    first = rows[0]
    if first.collection == "quran":
        surah, start = first.number.split(":")
        end = rows[-1].number.split(":")[1]
        number = f"{surah}:{start}" + (f"-{end}" if end != start else "")
    else:
        number = first.number
    return {
        "id": cid,
        "collection": first.collection,
        "number": number,
        "label": library.label(first.collection, number),
        "book": first.book,
        "grade": first.grade,
        "arabic": " ".join(r.arabic for r in rows),
        "indonesian": " ".join(r.indonesian for r in rows if r.indonesian),
        "search_text": search_text,
    }


def gather_candidates(db: Session, data: dict) -> list[dict]:
    candidates: list[dict] = []
    seen: set[tuple[str, str]] = set()
    raw_hadith = data.get("hadith") if isinstance(data.get("hadith"), list) else []
    for entry in raw_hadith[:MAX_QUERIES]:
        if not isinstance(entry, dict):
            continue
        arabic = entry.get("arabic") if isinstance(entry.get("arabic"), str) else ""
        keywords = entry.get("keywords") if isinstance(entry.get("keywords"), list) else []
        for row in library.search(db, arabic, keywords):
            if (row.collection, row.number) in seen:
                continue
            seen.add((row.collection, row.number))
            candidates.append(_candidate(f"C{len(candidates) + 1}", [row], arabic.strip()))
    raw_quran = data.get("quran") if isinstance(data.get("quran"), list) else []
    for entry in raw_quran[:4]:
        if not isinstance(entry, dict):
            continue
        surah, first = _int(entry.get("surah")), _int(entry.get("from"))
        last = _int(entry.get("to")) or first
        if surah is None or first is None:
            continue
        rows = library.verses(db, surah, first, min(last, first + 4))
        if rows and ("quran", rows[0].number) not in seen:
            seen.add(("quran", rows[0].number))
            candidates.append(_candidate(f"C{len(candidates) + 1}", rows, ""))
    return candidates[:MAX_CANDIDATES]


def build_refs(candidates: list[dict], data: dict) -> list[dict]:
    """The picked candidates as R1, R2, ... Unknown ids are an error the model can fix."""
    by_id = {c["id"]: c for c in candidates}
    picked = data.get("picked") if isinstance(data, dict) else None
    if not isinstance(picked, list):
        raise ValueError("balasan harus berisi daftar 'picked'")
    unknown = [str(p.get("id")) for p in picked if isinstance(p, dict) and p.get("id") not in by_id]
    if unknown:
        raise ValueError("id tidak ada di daftar: " + ", ".join(unknown[:5]))
    refs: list[dict] = []
    used: set[str] = set()
    for entry in picked:
        if not isinstance(entry, dict) or entry["id"] in used:
            continue
        used.add(entry["id"])
        c = by_id[entry["id"]]
        refs.append(
            {
                "key": f"R{len(refs) + 1}",
                "collection": c["collection"],
                "collection_name": library.COLLECTIONS.get(c["collection"], c["collection"]),
                "number": c["number"],
                "label": c["label"],
                "book": c["book"],
                "grade": c["grade"] or ("Shahih" if c["collection"] in library.SAHIHAYN else ""),
                "event": str(entry.get("event") or "").strip()[:300],
                "summary": str(entry.get("summary") or "").strip()[:600],
                "arabic": c["arabic"],
                "indonesian": c["indonesian"],
                "search_text": c["search_text"],
            }
        )
        if len(refs) >= MAX_REFS:
            break
    return refs


def find_refs(db: Session, item: FilmPlanItem, ask: Callable[[Callable[[str], str], Callable[[dict], object]], object]) -> list[dict]:
    """`ask(build_prompt, parse)` is the writer's re-asking model call."""
    candidates = ask(lambda problem: search_prompt(item, problem), lambda data: gather_candidates(db, data))
    if not candidates:
        return []
    return ask(lambda problem: pick_prompt(item, candidates, problem), lambda data: build_refs(candidates, data))


def refs_block(refs: list[dict] | None) -> str:
    """The prompt section that limits the script to the verified texts."""
    if refs is None:
        return ""
    if not refs:
        return (
            "\nAUTHENTIC REFERENCES: none were found in the hadith and Qur'an library for this episode. "
            "Every STORY shot's source_ref must be [PERLU RUJUKAN].\n"
        )
    lines = []
    for ref in refs:
        body = ref["indonesian"] or ref["arabic"]
        if len(body) > 700:
            body = body[:700] + " ..."
        grade = f" ({ref['grade']})" if ref["grade"] else ""
        lines.append(f"{ref['key']} - {ref['label']}{grade}: {ref['summary']}\n   Text: {body}")
    return (
        "\nAUTHENTIC REFERENCES (verified texts; the ONLY allowed sources for the story):\n"
        + "\n".join(lines)
        + "\n- Every STORY shot's source_ref lists the keys it relies on, e.g. \"R1\" or \"R1, R3\"; cite nothing "
        "else. Leave out any story detail these texts do not support; if a shot cannot be supported, its "
        "source_ref is [PERLU RUJUKAN].\n"
        "- Words of the Prophet ﷺ in narration follow the wording of the reference.\n"
    )


def source_problem(source_ref: str, refs: list[dict]) -> str | None:
    """Why a story shot's source_ref does not cite the verified texts properly, or None."""
    text = source_ref or ""
    if "[perlu rujukan]" in text.lower():
        return None
    keys = {ref["key"] for ref in refs}
    cited = {f"R{m}" for m in REF_KEY.findall(text)}
    if not cited:
        allowed = ", ".join(sorted(keys, key=lambda k: int(k[1:]))) or "[PERLU RUJUKAN]"
        return f"source_ref harus berisi kunci rujukan ({allowed})"
    unknown = sorted(cited - keys)
    if unknown:
        return "source_ref memakai rujukan yang tidak ada: " + ", ".join(unknown)
    return None
