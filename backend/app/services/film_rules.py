"""Pure rules for the Sirah film: Flow prompt template and script validation. No DB access."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from app.models.film import FilmCharacter, FilmSeries, FilmShot
from app.services.film_service import FACELESS

SHOT_SECONDS = 8
MAX_DIALOGUE_WORDS = 15
MAX_NARRATION_WORDS = 18
CONTEXT_LINES = 3
FRAME_KEYS = {"UMAR", "KAKEK"}
MISSING_REF = "[PERLU RUJUKAN]"

FORBIDDEN_ON_SCREEN: tuple[str, ...] = (
    "prophet", "messenger of god", "muhammad", "rasulullah", "rasul", "nabi",
    "ibrahim", "abraham", "ismail", "ishmael", "ishaq", "isaac", "yaqub", "jacob",
    "hajar", "hagar", "sarah", "abdullah bin abdul muthalib", "aminah", "khadijah",
    "aisyah", "aishah", "hafsah", "fatimah", "zainab", "ummu salamah", "hasan",
    "husain", "ali bin abi thalib",
    "muhamad", "ishak", "ismael", "yakub", "sara", "aisha", "khadija", "fatima",
    "husein", "husayn", "hussein",
    "abdullah", "ali", "luth", "lut", "ya'qub", "ya’qub",
    "saudah", "sawdah", "ummu habibah", "juwairiyah", "shafiyyah", "safiyyah", "maimunah", "mariyah",
    "maria al-qibtiyya", "maria al-qibtiyyah", "mariyah al-qibtiyyah",
    "ruqayyah", "ummu kultsum", "ummu kulthum",
)

AUTHENTIC_REPORTS = """AUTHENTIC REPORTS ONLY (the owner follows the salaf way):
- Use only what the Qur'an states and what is reported in sahih or hasan narrations, as the scholars of hadith judged them (e.g. Al-Bukhari, Muslim; graded by Al-Albani). Weak (dha'if) or baseless stories are NOT told, even if they are popular.
- Known weak stories that must NOT appear: the spider web and the doves at the cave of Tsur; the Prophet throwing dust on the heads of the men besieging his house; the song "Thala'al Badru" at the arrival in Madinah; "idzhabu fa antumut thulaqa'" at the conquest of Makkah; wonders at the Prophet's birth (Kisra's palace shaking, the Persian fire going out); the "nur Muhammad".
- Zamzam: the angel dug the ground with his heel (Al-Bukhari), not the baby's foot. The chest-opening: Jibril washed the heart with Zamzam water in a golden basin (Muslim).
- Prophet Ibrahim and the stars (Al-An'am 74-83): he was arguing against his people's star worship, never doubting or searching for his Lord.
- Prefer the wording of the sahih report; when a detail is disputed, leave it out instead of guessing."""

RULES_LINE = (
    "RULES: no text or subtitles on screen; no music; the Prophet (peace be upon him) never appears; "
    "ALL characters are faceless (blank smooth faces, no eyes/nose/mouth, or face in shadow); "
    "no lip movement; no blood; gentle, child-friendly."
)


def count_words(text: str) -> int:
    return len((text or "").split())


def _get(shot, name, default=None):
    if isinstance(shot, dict):
        return shot.get(name, default)
    return getattr(shot, name, default)


_SUFFIX = r"(?:'s|’s|s|-?nya)?"


def _forbidden_regex(terms: Iterable[str]) -> re.Pattern | None:
    cleaned = [t.strip().lower() for t in terms if isinstance(t, str) and t.strip()]
    if not cleaned:
        return None
    parts = [r"\s+".join(re.escape(w) for w in t.split()) for t in cleaned]
    return re.compile(r"\b(?:" + "|".join(parts) + r")" + _SUFFIX + r"\b", re.IGNORECASE)


def forbidden_terms_in(text: str, extra_forbidden: Sequence[str] = ()) -> list[str]:
    """Banned on-screen names found in `text` (underscores count as spaces, so NABI_IBRAHIM matches)."""
    pattern = _forbidden_regex([*FORBIDDEN_ON_SCREEN, *extra_forbidden])
    if not pattern or not isinstance(text, str):
        return []
    return [m.group(0) for m in pattern.finditer(text.replace("_", " "))]


def _text(value) -> str:
    return value if isinstance(value, str) else ""


def validate_shots(
    shots: list[dict],
    characters: dict[str, FilmCharacter],
    *,
    first_number: int,
    count: int,
    frame: bool,
    extra_forbidden: Sequence[str] = (),
) -> list[str]:
    problems: list[str] = []
    if len(shots) != count:
        problems.append(f"jumlah adegan {len(shots)}, seharusnya {count}")
    forbidden = _forbidden_regex([*FORBIDDEN_ON_SCREEN, *extra_forbidden])

    for index, shot in enumerate(shots):
        expected = first_number + index
        label = f"adegan {expected}"
        if not isinstance(shot, (dict, FilmShot)):
            problems.append(f"{label}: data adegan tidak valid")
            continue
        number = _get(shot, "number")
        if number != expected:
            problems.append(f"{label}: nomor seharusnya {expected}")

        # actions: list of dicts, contiguous 0 -> 8, each with text
        actions = _get(shot, "actions")
        texts: list[str] = []
        if not isinstance(actions, list) or not actions or not all(isinstance(a, dict) for a in actions):
            problems.append(f"{label}: aksi tidak valid")
        else:
            cursor = 0
            ok = True
            for act in actions:
                a, b = act.get("from"), act.get("to")
                if (
                    isinstance(a, bool) or isinstance(b, bool)
                    or not isinstance(a, int) or not isinstance(b, int)
                    or a != cursor or b <= a
                ):
                    ok = False
                    break
                cursor = b
            if not ok or cursor != SHOT_SECONDS:
                problems.append(f"{label}: aksi harus berurutan dari 0 sampai {SHOT_SECONDS} detik")
            for act in actions:
                text = act.get("text")
                if not isinstance(text, str) or not text.strip():
                    problems.append(f"{label}: teks aksi kosong")
                    break
            texts = [t for t in (act.get("text") for act in actions) if isinstance(t, str)]

        raw_keys = _get(shot, "characters")
        if not isinstance(raw_keys, list) or not all(isinstance(k, str) for k in raw_keys):
            problems.append(f"{label}: daftar tokoh tidak valid")
            keys: list[str] = []
        else:
            keys = raw_keys
        dialogue = _get(shot, "dialogue")
        speaker = ""
        line = ""
        tone_text = ""
        if dialogue is not None and not isinstance(dialogue, dict):
            problems.append(f"{label}: dialog tidak valid")
        elif dialogue is not None:
            speaker, tone, line = dialogue.get("speaker"), dialogue.get("tone"), dialogue.get("line")
            if not all(isinstance(v, str) and v.strip() for v in (speaker, tone, line)):
                problems.append(f"{label}: dialog harus punya pembicara, nada, dan kalimat")
                speaker, line = _text(speaker), _text(line)
            tone_text = _text(tone)
        for key in keys:
            if key not in characters:
                problems.append(f"{label}: tokoh {key} tidak dikenal")
        if speaker and speaker not in characters:
            problems.append(f"{label}: pembicara {speaker} tidak dikenal")
        for key in dict.fromkeys(keys):
            known = characters.get(key)
            if known is None:
                continue
            hits = forbidden_terms_in(f"{key} {known.name} {known.description}", extra_forbidden)
            if hits:
                problems.append(f"{label}: tokoh {key} memuat '{hits[0]}' yang tidak boleh tampil di layar")

        if frame:
            if not keys or not set(keys) <= FRAME_KEYS:
                problems.append(f"{label}: adegan bingkai hanya boleh berisi UMAR dan KAKEK")
            if speaker and speaker not in FRAME_KEYS:
                problems.append(f"{label}: pembicara adegan bingkai hanya UMAR atau KAKEK")
        else:
            if FRAME_KEYS & set(keys) or speaker in FRAME_KEYS:
                problems.append(f"{label}: UMAR dan KAKEK tidak boleh muncul di adegan cerita")

        if forbidden:
            fields = [
                ("start_frame", _text(_get(shot, "start_frame"))),
                ("camera", _text(_get(shot, "camera"))),
                ("location", _text(_get(shot, "location"))),
                ("ambience", _text(_get(shot, "ambience"))),
                ("nada dialog", tone_text),
                ("pembicara", speaker),
            ] + [("aksi", t) for t in texts]
            for field, text in fields:
                match = forbidden.search(text)
                if match:
                    problems.append(f"{label}: '{match.group(0)}' tidak boleh tampil di layar ({field})")

        if count_words(line) > MAX_DIALOGUE_WORDS:
            problems.append(f"{label}: dialog lebih dari {MAX_DIALOGUE_WORDS} kata")
        if count_words(_text(_get(shot, "narration"))) > MAX_NARRATION_WORDS:
            problems.append(f"{label}: narasi lebih dari {MAX_NARRATION_WORDS} kata")
        if not _text(_get(shot, "source_ref")).strip():
            problems.append(f"{label}: sumber (source_ref) kosong")
    return problems


def _all_texts(shot) -> list[str]:
    dialogue = _get(shot, "dialogue")
    texts = [_text(_get(shot, name)) for name in (
        "narration", "source_ref", "start_frame", "camera", "location", "ambience", "part_title")]
    if isinstance(dialogue, dict):
        texts += [_text(dialogue.get(k)) for k in ("line", "tone", "speaker")]
    actions = _get(shot, "actions")
    if isinstance(actions, list):
        texts += [_text(a.get("text")) for a in actions if isinstance(a, dict)]
    return texts


def has_missing_reference(shots: Iterable[FilmShot | dict], extra_texts: Iterable[str] = ()) -> bool:
    """True when the marker appears in any text of any shot (or in the extra texts, e.g. title and lesson)."""
    marker = MISSING_REF.lower()
    for text in extra_texts:
        if marker in _text(text).lower():
            return True
    for shot in shots:
        if any(marker in t.lower() for t in _all_texts(shot)):
            return True
    return False


def _on_screen(characters: dict[str, FilmCharacter], shot: FilmShot) -> list[FilmCharacter]:
    return [characters[k] for k in (shot.characters or []) if k in characters]


def speaker_framing(speaker: str) -> str:
    """A speaking faceless character tends to get a mouth in Flow: keep every face away from the camera."""
    return (
        f"FRAMING: {speaker} is seen from behind or over the shoulder while speaking, head turned away from the camera; "
        "every face stays turned away or hidden in soft shadow; the voice is heard with no mouth or lips on screen."
    )


def spoken_lines(shots: Iterable[FilmShot]) -> list[str]:
    """What is heard in these shots, in order: dialogue as SPEAKER: "line", narration as NARRATOR: "text"."""
    out: list[str] = []
    for s in shots:
        d = s.dialogue
        if isinstance(d, dict) and _text(d.get("line")).strip():
            out.append(f'{d.get("speaker", "")}: "{d["line"].strip()}"')
        if _text(s.narration).strip():
            out.append(f'NARRATOR: "{s.narration.strip()}"')
    return out


def continues_from(shot: FilmShot, before: Sequence[FilmShot]) -> int | None:
    """The previous shot's number when this shot stays in the same place, so the clip extends that one."""
    if not before:
        return None
    prev = before[-1]
    same = _text(prev.location).strip().lower() == _text(shot.location).strip().lower()
    return prev.number if same and _text(shot.location).strip() else None


CONTINUITY_LINE = (
    "CONTINUITY: continues straight from the previous clip - same room, same furniture, same seating positions, "
    "same light; starts exactly where the previous clip ended."
)


def build_flow_prompt(
    series: FilmSeries,
    characters: dict[str, FilmCharacter],
    shot: FilmShot,
    before: Sequence[FilmShot] = (),
) -> str:
    """`before` is every earlier shot of the episode in order: it gives the conversation and the continuity."""
    lines = [
        f"STYLE: {series.style}, 16:9, 24fps.",
        "CHARACTERS (identical every scene):",
    ]
    for c in _on_screen(characters, shot):
        lines.append(f"  - {c.key}: {c.description}, {FACELESS}.")
    lines.append(f"SETTING: {shot.location}")
    if continues_from(shot, before) is not None:
        lines.append(CONTINUITY_LINE)
    lines.append(f"CAMERA: {shot.camera}")
    if shot.dialogue:
        lines.append(speaker_framing(shot.dialogue["speaker"]))
    lines.append(f"ACTION (0-{SHOT_SECONDS}s):")
    for act in shot.actions or []:
        lines.append(f"  {act['from']}-{act['to']}s  {act['text']}")
    if shot.dialogue:
        d = shot.dialogue
        context = spoken_lines(before)[-CONTEXT_LINES:]
        if context:
            lines.append("CONVERSATION SO FAR (context only, do NOT speak these lines):")
            lines.extend(f"  {line}" for line in context)
        lines.append(f'DIALOGUE: {d["speaker"]} ({d["tone"]}, Indonesian): "{d["line"]}"')
        if context:
            lines.append(
                "Spoken as a natural reply to the conversation above, after a short pause; "
                "only this one line is spoken in this clip."
            )
    lines.append(f"AUDIO: {shot.ambience}. No music.")
    lines.append(RULES_LINE)
    return "\n".join(lines)


def picture_prompt(series: FilmSeries, characters: dict[str, FilmCharacter], shot: FilmShot) -> str:
    cast = "; ".join(f"{c.description}, {FACELESS}" for c in _on_screen(characters, shot))
    return f"{series.style}, {shot.start_frame}, {cast}, all characters faceless, no text"


def sheet_prompt(series: FilmSeries, character: FilmCharacter) -> str:
    return (
        f"{series.style}, character turnaround sheet, front, side and back view, full body, "
        f"{character.description}, {FACELESS}, plain light background, no text"
    )
