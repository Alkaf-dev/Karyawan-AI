from app.models.film import FilmCharacter, FilmSeries, FilmShot
from app.services.film_rules import (
    build_flow_prompt,
    continues_from,
    count_words,
    has_missing_reference,
    picture_prompt,
    sheet_prompt,
    validate_shots,
)
from app.services.film_service import FACELESS

RULES = (
    "RULES: no text or subtitles on screen; no music; the Prophet (peace be upon him) never appears; "
    "ALL characters are faceless (blank smooth faces, no eyes/nose/mouth, or face in shadow); "
    "no lip movement; no blood; gentle, child-friendly."
)


def _series(extra=None):
    return FilmSeries(title="Sirah", style="3D animated feature film", extra_forbidden=extra or [])


def _chars():
    return {
        "UMAR": FilmCharacter(key="UMAR", name="Umar", kind="frame", description="boy, about 10"),
        "KAKEK": FilmCharacter(key="KAKEK", name="Kakek", kind="frame", description="elderly grandfather"),
        "ABU_BAKR": FilmCharacter(key="ABU_BAKR", name="Abu Bakar", kind="companion", description="tall man, grey robe"),
        "GURU": FilmCharacter(key="GURU", name="Guru", kind="ordinary", description="old guide, brown cloak"),
    }


def _shot(number=1, **kw):
    data = dict(
        number=number,
        location="a dark desert road",
        characters=["GURU", "ABU_BAKR"],
        start_frame="two men stand at a cave mouth",
        camera="slow push in",
        actions=[{"from": 0, "to": 3, "text": "they look out"}, {"from": 3, "to": 8, "text": "they walk away"}],
        dialogue={"speaker": "GURU", "tone": "whispering", "line": "Mereka berangkat malam ini"},
        narration="Malam itu sunyi.",
        ambience="wind in the desert",
        source_ref="Ar-Rahiq Al-Makhtum",
    )
    data.update(kw)
    return FilmShot(**data)


def _dict(shot):
    return {k: getattr(shot, k) for k in (
        "number", "location", "characters", "start_frame", "camera", "actions",
        "dialogue", "narration", "ambience", "source_ref")}


def _validate(shots, **kw):
    args = dict(first_number=1, count=len(shots), frame=False)
    args.update(kw)
    return validate_shots([_dict(s) for s in shots], _chars(), **args)


def test_prompt_has_every_fixed_block():
    shot = _shot(dialogue={"speaker": "UMAR", "tone": "whispering", "line": "Mereka berangkat malam ini"})
    text = build_flow_prompt(_series(), _chars(), shot)
    assert "STYLE: 3D animated feature film, 16:9, 24fps." in text
    assert f"  - GURU: old guide, brown cloak, {FACELESS}." in text
    assert f"  - ABU_BAKR: tall man, grey robe, {FACELESS}." in text
    assert "ACTION (0-8s):" in text
    assert "0-3s" in text
    assert "No music." in text
    assert RULES in text
    assert 'DIALOGUE: UMAR (whispering, Indonesian): "Mereka berangkat malam ini"' in text
    framing = next(line for line in text.splitlines() if line.startswith("FRAMING:"))
    assert "UMAR is seen from behind" in framing and "no mouth" in framing
    assert text.index("CAMERA:") < text.index("FRAMING:") < text.index("ACTION")


def test_prompt_carries_the_last_lines_of_the_conversation():
    before = [
        _shot(1, dialogue={"speaker": "UMAR", "tone": "curious", "line": "Satu"}, narration=""),
        _shot(2, dialogue={"speaker": "GURU", "tone": "warm", "line": "Dua"}, narration="Tiga"),
        _shot(3, dialogue=None, narration="Empat"),
    ]
    shot = _shot(4, dialogue={"speaker": "UMAR", "tone": "curious", "line": "Lima"}, narration="")
    text = build_flow_prompt(_series(), _chars(), shot, before)
    assert "CONVERSATION SO FAR (context only, do NOT speak these lines):" in text
    assert '  GURU: "Dua"' in text and '  NARRATOR: "Tiga"' in text and '  NARRATOR: "Empat"' in text
    assert '"Satu"' not in text  # only the last three lines
    assert text.index("CONVERSATION SO FAR") < text.index("DIALOGUE: UMAR") < text.index("natural reply")
    assert "only this one line is spoken" in text


def test_first_shot_and_silent_shots_get_no_conversation():
    first = build_flow_prompt(_series(), _chars(), _shot(1))
    assert "CONVERSATION SO FAR" not in first and "natural reply" not in first and "CONTINUITY:" not in first
    silent = build_flow_prompt(_series(), _chars(), _shot(2, dialogue=None), [_shot(1)])
    assert "CONVERSATION SO FAR" not in silent


def test_clip_in_the_same_place_continues_the_previous_one():
    prev = _shot(1)
    same = build_flow_prompt(_series(), _chars(), _shot(2), [prev])
    assert "CONTINUITY: continues straight from the previous clip" in same
    assert same.index("SETTING:") < same.index("CONTINUITY:") < same.index("CAMERA:")
    elsewhere = build_flow_prompt(_series(), _chars(), _shot(2, location="a quiet house at dusk"), [prev])
    assert "CONTINUITY:" not in elsewhere
    assert continues_from(_shot(2), [prev]) == 1
    assert continues_from(_shot(2, location="A Dark Desert Road "), [prev]) == 1
    assert continues_from(_shot(2, location="a quiet house"), [prev]) is None
    assert continues_from(_shot(1), []) is None


def test_prompt_without_dialogue_has_no_dialogue_line():
    text = build_flow_prompt(_series(), _chars(), _shot(dialogue=None))
    assert "DIALOGUE:" not in text and "FRAMING:" not in text
    assert "AUDIO: wind in the desert. No music." in text




def _msgs(problems):
    return " | ".join(problems)


def _raw(**kw):
    """Validate one shot built as a dict, allowing malformed values."""
    data = _dict(_shot())
    data.update(kw)
    return validate_shots([data], _chars(), first_number=1, count=1, frame=False)


def test_validator_flags_forbidden_and_long_lines():
    problems = _validate([_shot(start_frame="the Prophet walks")])
    assert len(problems) == 1 and "adegan 1" in problems[0] and "Prophet" in problems[0]
    assert any("adegan 1: narasi lebih dari 18 kata" in p for p in _validate([_shot(narration=" ".join(["kata"] * 19))]))
    long_line = " ".join(["kata"] * 16)
    assert any("dialog lebih dari 15 kata" in p for p in _validate(
        [_shot(dialogue={"speaker": "GURU", "tone": "calm", "line": long_line})]))
    assert "pembicara NOBODY tidak dikenal" in _msgs(
        _validate([_shot(dialogue={"speaker": "NOBODY", "tone": "calm", "line": "halo"})]))
    assert "aksi harus berurutan dari 0 sampai 8" in _msgs(
        _validate([_shot(actions=[{"from": 0, "to": 3, "text": "a"}, {"from": 3, "to": 6, "text": "b"}])]))


def test_validator_accepts_a_clean_part():
    shots = [_shot(1), _shot(2, dialogue=None)]
    assert _validate(shots) == []


def test_validator_flags_count_numbering_and_gaps():
    assert "jumlah adegan 1, seharusnya 2" in _msgs(_validate([_shot(1)], count=2))
    assert "nomor seharusnya 1" in _msgs(_validate([_shot(5)], first_number=1))
    gap = [{"from": 0, "to": 3, "text": "a"}, {"from": 4, "to": 8, "text": "b"}]
    assert "aksi harus berurutan" in _msgs(_validate([_shot(actions=gap)]))
    assert "source_ref" in _msgs(_validate([_shot(source_ref="")]))
    assert "tokoh GHOST tidak dikenal" in _msgs(_validate([_shot(characters=["GHOST"])]))


def test_frame_and_story_shots_keep_their_casts():
    frame_ok = _shot(characters=["UMAR", "KAKEK"], dialogue={"speaker": "UMAR", "tone": "soft", "line": "Kek?"})
    assert _validate([frame_ok], frame=True) == []
    # ABU_BAKR is a known character, so only the frame-cast rule can fire
    msgs = _msgs(_validate([_shot(characters=["UMAR", "ABU_BAKR"], dialogue=None)], frame=True))
    assert "adegan bingkai hanya boleh berisi UMAR dan KAKEK" in msgs
    assert "tidak dikenal" not in msgs
    assert "adegan bingkai hanya boleh" in _msgs(_validate([_shot(characters=[], dialogue=None)], frame=True))
    story_talk = _shot(characters=["GURU"], dialogue={"speaker": "UMAR", "tone": "soft", "line": "Kek?"})
    assert "UMAR dan KAKEK tidak boleh muncul di adegan cerita" in _msgs(_validate([story_talk], frame=False))
    assert "UMAR dan KAKEK tidak boleh muncul" in _msgs(
        _validate([_shot(characters=["UMAR"], dialogue=None)], frame=False))


def test_prophets_and_their_families_are_banned_on_screen():
    for name in ("Ibrahim", "Hajar"):
        assert name in _msgs(_validate([_shot(start_frame=f"{name} stands by the tent")]))
    assert "Zaid" in _msgs(_validate([_shot(start_frame="Zaid waits")], extra_forbidden=["Zaid"]))
    assert "Ali bin Abi Thalib" in _msgs(
        _validate([_shot(actions=[{"from": 0, "to": 8, "text": "Ali bin Abi Thalib sleeps"}])]))
    ok = _shot(narration="Nabi Ibrahim dan Hajar berdoa dan Zaid menunggu")
    assert _validate([ok], extra_forbidden=["Zaid"]) == []
    assert _validate([_shot(start_frame="a hasanah of grain")]) == []


def test_suffix_plural_and_spelling_variants_are_caught():
    for text in ("the prophets gather", "the Prophet's tent", "the Prophet’s tent", "Ibrahimnya berdiri",
                 "nabinya duduk", "rasulnya pergi", "rasul-nya pergi", "Muhamad walks", "Ishak waits",
                 "Husein runs", "Khadija sits", "Aisha speaks", "Fatima smiles"):
        problems = _validate([_shot(start_frame=text)])
        assert len(problems) == 1 and "tidak boleh tampil di layar" in problems[0], text
    assert _validate([_shot(start_frame="Zaidnya waits")], extra_forbidden=["Zaid"])
    assert _validate([_shot(start_frame="a hasanah, sarapan, nabilah")]) == []


def test_action_texts_are_scanned_separately():
    actions = [{"from": 0, "to": 4, "text": "they greet the na"}, {"from": 4, "to": 8, "text": "bi arrives"}]
    assert _validate([_shot(actions=actions)]) == []


def test_malformed_model_output_never_raises():
    assert "aksi tidak valid" in _msgs(_raw(actions="oops"))
    assert "aksi tidak valid" in _msgs(_raw(actions=["x"]))
    assert "aksi tidak valid" in _msgs(_raw(actions=None))
    assert "dialog tidak valid" in _msgs(_raw(dialogue="halo"))
    assert "daftar tokoh tidak valid" in _msgs(_raw(characters="GURU"))
    assert "daftar tokoh tidak valid" in _msgs(_raw(characters=[1, 2]))
    assert "teks aksi kosong" in _msgs(_raw(actions=[{"from": 0, "to": 8, "text": ""}]))
    assert "dialog harus punya" in _msgs(_raw(dialogue={"speaker": "GURU", "line": "halo"}))
    assert "dialog harus punya" in _msgs(_raw(dialogue={"speaker": "GURU", "tone": "x", "line": ""}))
    assert "dialog harus punya" in _msgs(_raw(dialogue={"speaker": "", "tone": "x", "line": "halo"}))
    assert _raw(start_frame=None, camera=5, narration=None, source_ref=None)
    assert validate_shots(["junk"], _chars(), first_number=1, count=1, frame=False)


def test_valid_shot_always_builds_a_prompt():
    shot = _shot()
    assert _validate([shot]) == []
    assert "ACTION (0-8s):" in build_flow_prompt(_series(), _chars(), shot)


def test_missing_reference_marker_detected():
    assert has_missing_reference([_shot(), _shot(narration="Ini [PERLU RUJUKAN]")])
    assert has_missing_reference([_dict(_shot(source_ref="[PERLU RUJUKAN]"))])
    assert has_missing_reference([_shot(dialogue={"speaker": "GURU", "tone": "x", "line": "[PERLU RUJUKAN]"})])
    assert has_missing_reference([_shot(narration="ini [perlu rujukan]")])
    assert not has_missing_reference([_shot(), _dict(_shot())])
    assert not has_missing_reference([{"dialogue": "bad", "narration": None, "source_ref": 3}])


def test_helpers():
    assert count_words("satu dua  tiga") == 3
    shot = _shot()
    assert picture_prompt(_series(), _chars(), shot).endswith(", all characters faceless, no text")
    assert "character turnaround sheet" in sheet_prompt(_series(), _chars()["GURU"])


def test_on_screen_characters_are_screened_for_banned_names():
    from app.services.film_rules import forbidden_terms_in

    assert forbidden_terms_in("NABI_IBRAHIM") == ["NABI"] or forbidden_terms_in("NABI_IBRAHIM")
    assert forbidden_terms_in("old guide, brown cloak") == []
    chars = _chars()
    chars["SESEORANG"] = FilmCharacter(key="SESEORANG", name="Seseorang", kind="companion", description="Ismail the boy")
    chars["NABI_X"] = FilmCharacter(key="NABI_X", name="X", kind="companion", description="man")
    for key in ("SESEORANG", "NABI_X"):
        problems = validate_shots([_dict(_shot(characters=[key], dialogue=None))], chars,
                                  first_number=1, count=1, frame=False)
        assert any("tidak boleh tampil" in p and key in p for p in problems), problems

def test_plan_and_script_prompts_demand_authentic_reports():
    from types import SimpleNamespace

    from app.services.film_plan import build_prompt
    from app.services.film_rules import AUTHENTIC_REPORTS
    from app.services.film_script import CONTENT_RULES

    assert AUTHENTIC_REPORTS in CONTENT_RULES
    plan = build_prompt(SimpleNamespace(title="Film Sirah", extra_forbidden=[]))
    assert AUTHENTIC_REPORTS in plan
    assert "search for the truth" not in plan
    for weak in ("spider web", "Thala'al Badru", "thulaqa'"):
        assert weak in AUTHENTIC_REPORTS
