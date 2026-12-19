from __future__ import annotations

import pytest
from sqlalchemy import delete

from app.core.database import SessionLocal
from app.models.film import HadithText
from app.services import hadith_library as library
from tests.test_film_script import (
    _approved_series,
    _episode,
    _fake,
    _next,
    _outline,
    _part,
    _shot,
    prompts,
)

ZAMZAM_AR = "فَإِذَا هُوَ بِالْمَلَكِ عِنْدَ مَوْضِعِ زَمْزَمَ فَبَحَثَ بِعَقِبِهِ"
CAVE_AR = "مَا ظَنُّكَ يَا أَبَا بَكْرٍ بِاثْنَيْنِ اللَّهُ ثَالِثُهُمَا"
WEAK_AR = "فَنَسَجَتِ الْعَنْكَبُوتُ عَلَى بَابِ الْغَارِ"


def _fake_cdn(url: str) -> dict:
    edition = url.rsplit("/", 1)[1].removesuffix(".json")
    lang, name = edition.split("-", 1)
    if name == "bukhari":
        if lang == "ara":
            return {
                "metadata": {"sections": {"60": "Hadits-hadits para Nabi", "65": "Tafsir"}},
                "hadiths": [
                    {"hadithnumber": 3364, "text": ZAMZAM_AR, "grades": [], "reference": {"book": 60, "hadith": 1}},
                    {"hadithnumber": 4663, "text": CAVE_AR, "grades": [], "reference": {"book": 65, "hadith": 2}},
                ],
            }
        return {"hadiths": [
            {"hadithnumber": 3364, "text": "", "grades": []},
            {"hadithnumber": 4663, "text": "Apa dugaanmu wahai Abu Bakar dengan dua orang, Allah yang ketiganya.",
             "grades": []},
        ]}
    if name == "tirmidhi":
        if lang == "ara":
            return {"metadata": {"sections": {}}, "hadiths": [
                {"hadithnumber": 1, "text": WEAK_AR, "grades": [], "reference": {"book": 1, "hadith": 1}}]}
        return {"hadiths": [{"hadithnumber": 1, "text": "Laba-laba bersarang di pintu gua.",
                             "grades": [{"name": "Al-Albani", "grade": "Daif"}]}]}
    if name.startswith("quran") or name.startswith("kingfahd"):
        text = "ثَانِيَ اثْنَيْنِ إِذْ هُمَا فِي الْغَارِ" if lang == "ara" else "salah seorang dari dua orang di dalam gua"
        return {"quran": [{"chapter": 9, "verse": 40, "text": text}]}
    return {"metadata": {"sections": {}}, "hadiths": []}


@pytest.fixture
def hadith_library(client):  # client: the app has made the tables
    db = SessionLocal()
    try:
        counts = library.import_all(db, download=_fake_cdn)
    finally:
        db.close()
    yield counts
    db = SessionLocal()
    try:
        db.execute(delete(HadithText))
        db.commit()
    finally:
        db.close()


def test_normalize_and_grades():
    assert library.normalize_arabic("بِاثْنَيْنِ، اللَّهُ") == "باثنين الله"
    assert library.normalize_arabic("إِذْ") == library.normalize_arabic("اذ")
    assert library.grade_is_accepted("bukhari", "")
    assert library.grade_is_accepted("tirmidhi", "Hasan Sahih")
    assert not library.grade_is_accepted("tirmidhi", "Daif")
    assert not library.grade_is_accepted("abudawud", "Very Daif Isnaad")
    assert not library.grade_is_accepted("nasai", "")


def test_import_and_search_drop_weak_reports(hadith_library):
    assert hadith_library["bukhari"] == 2 and hadith_library["tirmidhi"] == 1 and hadith_library["quran"] == 1
    db = SessionLocal()
    try:
        found = library.search(db, "ما ظنك يا ابا بكر باثنين")
        assert [(h.collection, h.number) for h in found] == [("bukhari", "4663")]
        assert found[0].book == "Tafsir"
        assert [h.number for h in library.search(db, "", ["Abu Bakar", "ketiganya"])] == ["4663"]
        assert library.search(db, "فنسجت العنكبوت على باب الغار") == []  # dha'if per Al-Albani
        assert library.search(db, "", ["laba-laba", "gua"]) == []
        assert [v.number for v in library.verses(db, 9, 40, 40)] == ["9:40"]
    finally:
        db.close()


def _story_part(first: int, count: int, ref: str) -> dict:
    return {"shots": [_shot(first + i, False, source_ref=ref) for i in range(count)]}


def _research() -> list:
    search = {
        "hadith": [
            {"event": "Gua Tsur", "arabic": "ما ظنك يا أبا بكر باثنين", "keywords": []},
            {"event": "laba-laba", "arabic": "فنسجت العنكبوت على باب الغار", "keywords": ["laba-laba", "gua"]},
            {"event": "Zamzam", "arabic": "بالملك عند موضع زمزم فبحث بعقبه", "keywords": []},
        ],
        "quran": [{"event": "dua orang di gua", "surah": 9, "from": 40, "to": 40}],
    }
    pick = {"picked": [
        {"id": "C1", "event": "Gua Tsur", "summary": "Nabi menenangkan Abu Bakar di gua."},
        {"id": "C3", "event": "Ayat gua", "summary": "Allah menolong Nabi saat berdua di gua."},
    ]}
    return [search, pick]


def test_script_cites_only_verified_texts(client, owner_headers, business, monkeypatch, hadith_library):
    story = [_story_part(3, 12, "R1"), _story_part(15, 6, "R1, R2"), _story_part(21, 12, "R2"),
             _story_part(33, 4, "[PERLU RUJUKAN]")]
    bad_story = _story_part(3, 12, "R9")
    replies = [*_research(), _outline(), _part(1, 2, True), bad_story, *story, _part(37, 2, True)]
    _fake(monkeypatch, replies)
    series = _approved_series(client, owner_headers, business)
    response = _next(client, owner_headers, series["id"])
    episode = _episode(client, owner_headers, response.json()["id"])
    assert episode["status"] == "needs_approval", episode["error"]

    refs = episode["refs"]
    assert [r["key"] for r in refs] == ["R1", "R2"]
    assert refs[0]["label"] == "Shahih Al-Bukhari no. 4663" and refs[0]["arabic"] == CAVE_AR
    assert refs[0]["grade"] == "Shahih" and refs[0]["search_text"] == "ما ظنك يا أبا بكر باثنين"
    assert refs[1]["label"] == "QS 9:40" and "dua orang" in refs[1]["indonesian"]

    # The weak spider report never reached the model; the Zamzam hadith was offered but not picked.
    pick_prompt = prompts[1]
    assert "Laba-laba" not in pick_prompt and "C2 - Shahih Al-Bukhari no. 3364" in pick_prompt
    outline_prompt = prompts[2]
    assert "R1 - Shahih Al-Bukhari no. 4663" in outline_prompt and "R2 - QS 9:40" in outline_prompt
    # The story part citing an unknown R9 was asked again.
    assert "R9" in prompts[5] and "tidak ada" in prompts[5]
    assert [s["source_ref"] for s in episode["shots"]][2] == "R1"


def test_no_verified_text_forces_missing_reference(client, owner_headers, business, monkeypatch, hadith_library):
    story = [_story_part(3, 12, "[PERLU RUJUKAN]"), _story_part(15, 6, "[PERLU RUJUKAN]"),
             _story_part(21, 12, "[PERLU RUJUKAN]"), _story_part(33, 4, "[PERLU RUJUKAN]")]
    replies = [{"hadith": [], "quran": []}, _outline(), _part(1, 2, True), *story, _part(37, 2, True)]
    _fake(monkeypatch, replies)
    series = _approved_series(client, owner_headers, business)
    episode = _episode(client, owner_headers, _next(client, owner_headers, series["id"]).json()["id"])
    assert episode["status"] == "needs_approval" and episode["refs"] == []
    assert "none were found" in prompts[1]


def test_unknown_pick_is_reasked(client, owner_headers, business, monkeypatch, hadith_library):
    search, pick = _research()
    story = [_story_part(3, 12, "R1"), _story_part(15, 6, "R1"), _story_part(21, 12, "R1"), _story_part(33, 4, "R1")]
    replies = [search, {"picked": [{"id": "C99", "summary": "x"}]}, pick, _outline(), _part(1, 2, True), *story,
               _part(37, 2, True)]
    _fake(monkeypatch, replies)
    series = _approved_series(client, owner_headers, business)
    episode = _episode(client, owner_headers, _next(client, owner_headers, series["id"]).json()["id"])
    assert episode["status"] == "needs_approval" and len(episode["refs"]) == 2
    assert "C99" in prompts[2]


def test_without_library_the_script_is_written_as_before(client, owner_headers, business, monkeypatch):
    from tests.test_film_script import _clean_run

    _fake(monkeypatch, _clean_run())
    series = _approved_series(client, owner_headers, business)
    episode = _episode(client, owner_headers, _next(client, owner_headers, series["id"]).json()["id"])
    assert episode["status"] == "needs_approval" and episode["refs"] is None
    assert "AUTHENTIC REFERENCES" not in prompts[0]
