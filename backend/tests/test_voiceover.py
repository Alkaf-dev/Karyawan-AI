from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.core.config import settings
from app.core.database import SessionLocal
from app.services import media as media_module
from app.services.budget import BudgetService
from app.services.content_factory import narration_text
from app.services.media import MediaService, split_for_tts


def test_narration_text_drops_directions_and_headings():
    body = (
        "## 1. Hutan Tarik\n\nRaden Wijaya membuka hutan Tarik. [DIPERDEBATKAN]\n\n"
        "[VISUAL] Peta Jawa tahun 1293.\n\n### Catatan\n**Majapahit** berdiri."
    )
    text = narration_text("Pernahkah kamu bertanya?", body, "Subscribe ya.")
    assert "VISUAL" not in text and "Peta Jawa" not in text
    assert "#" not in text and "Hutan Tarik\n" not in text and "Catatan" not in text
    assert "DIPERDEBATKAN" not in text and "*" not in text
    assert text.startswith("Pernahkah kamu bertanya?")
    assert "Raden Wijaya membuka hutan Tarik." in text and "Majapahit berdiri." in text
    assert text.endswith("Subscribe ya.")


def test_split_for_tts_respects_limit_and_sentences():
    text = "Kalimat pendek yang cukup panjang untuk diuji. " * 300
    chunks = split_for_tts(text, limit=1000)
    assert len(chunks) > 1
    assert all(len(chunk) <= 1000 for chunk in chunks)
    assert all(chunk.endswith(".") for chunk in chunks)
    assert " ".join(chunks) == " ".join(text.split())


def test_split_for_tts_hard_splits_giant_sentence():
    chunks = split_for_tts("kata " * 2000, limit=500)
    assert all(len(chunk) <= 500 for chunk in chunks)


class _FakeResponse:
    def __init__(self, content: bytes):
        self.status_code = 200
        self.content = content
        self.text = ""


class _FakeClient:
    calls: list[dict] = []

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, headers=None, json=None):
        _FakeClient.calls.append(json)
        return _FakeResponse(f"part{len(_FakeClient.calls)}".encode())


def test_synthesize_speech_chunks_joins_and_charges(client, owner_headers, business, monkeypatch, tmp_path):
    month = BudgetService.current_month()
    client.put(
        f"/api/v1/businesses/{business['id']}/budgets",
        headers=owner_headers,
        json={"month": month, "total_amount": "5", "ai_budget": "4"},
    )
    _FakeClient.calls = []
    monkeypatch.setattr(media_module, "resolve_api_key", lambda db, provider: "sk-test")
    monkeypatch.setattr(media_module.httpx, "Client", _FakeClient)
    monkeypatch.setattr(media_module, "ffmpeg_available", lambda: True)
    monkeypatch.setattr(media_module, "join_mp3_parts", lambda parts: b"|".join(parts))
    monkeypatch.setattr(settings, "tts_model", "gpt-4o-mini-tts")

    text = "Majapahit berdiri pada tahun seribu dua ratus sembilan puluh tiga. " * 150  # ~10k chars
    db = SessionLocal()
    try:
        business_id = uuid.UUID(business["id"])
        url, path = MediaService(db).synthesize_speech(text, business_id=business_id)
        assert len(_FakeClient.calls) == 3
        assert all(len(call["input"]) <= 4000 for call in _FakeClient.calls)
        assert all(call["voice"] == settings.tts_voice and "instructions" in call for call in _FakeClient.calls)
        assert path.read_bytes() == b"part1|part2|part3"
        spent = BudgetService(db).get_budget(business_id).ai_spent
        expected = (Decimal(sum(len(c["input"]) for c in _FakeClient.calls)) * Decimal("0.000015")).quantize(
            Decimal("0.000001")
        )
        assert spent == expected
    finally:
        db.close()


def test_long_narration_without_ffmpeg_fails_before_spending(client, owner_headers, business, monkeypatch):
    from app.core.errors import MediaToolNotConfiguredError

    _FakeClient.calls = []
    monkeypatch.setattr(media_module, "resolve_api_key", lambda db, provider: "sk-test")
    monkeypatch.setattr(media_module.httpx, "Client", _FakeClient)
    monkeypatch.setattr(media_module, "ffmpeg_available", lambda: False)
    db = SessionLocal()
    try:
        with pytest.raises(MediaToolNotConfiguredError):
            MediaService(db).synthesize_speech("Kalimat. " * 1000, business_id=uuid.UUID(business["id"]))
        assert _FakeClient.calls == []
    finally:
        db.close()
