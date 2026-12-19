from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.film import FilmPlanItem
from app.services.content_factory import ContentFactory

prompts: list[str] = []


def _items(n: int) -> dict:
    return {
        "items": [
            {
                "title": f"Episode {i}",
                "era": "Era",
                "summary": "Ringkasan.",
                "key_events": ["a", "b"],
                "source_book": "Al-Qur'an; Qashashul Anbiya (Ibnu Katsir)",
            }
            for i in range(1, n + 1)
        ]
    }


def _fake(monkeypatch, replies):
    """Fake the free model; `replies` is a list of dicts returned in turn (last one repeats)."""
    prompts.clear()
    monkeypatch.setattr(settings, "visual_planning_provider", "gemini")
    monkeypatch.setattr(settings, "visual_planning_model", "free-model")
    monkeypatch.setattr(settings, "visual_planning_fallback_models", "")
    monkeypatch.setattr("app.services.ai.provider_is_configured", lambda *a, **k: True)
    calls = {"n": 0}

    def fake_llm(self, **kwargs):
        prompts.append(kwargs["prompt"])
        reply = replies[min(calls["n"], len(replies) - 1)]
        calls["n"] += 1

        class Result:
            @staticmethod
            def try_json():
                return reply

        return Result(), None

    monkeypatch.setattr(ContentFactory, "_run_llm", fake_llm)
    return calls


def _budget(business_id):
    from app.models.business import BusinessBudget
    from app.services.budget import BudgetService

    db = SessionLocal()
    try:
        if not db.scalar(select(BusinessBudget).where(BusinessBudget.business_id == business_id)):
            db.add(
                BusinessBudget(
                    business_id=business_id,
                    month=BudgetService.current_month(),
                    total_amount=Decimal("5"),
                    ai_budget=Decimal("4"),
                )
            )
            db.commit()
    finally:
        db.close()


def _series(client, owner_headers, business) -> dict:
    return client.post(
        "/api/v1/films/series", headers=owner_headers, json={"business_id": business["id"], "title": "Sirah"}
    ).json()


def _generate(client, owner_headers, series_id):
    return client.post(f"/api/v1/films/series/{series_id}/plan", headers=owner_headers)


def _plan(client, owner_headers, series_id) -> list[dict]:
    response = client.get(f"/api/v1/films/series/{series_id}/plan", headers=owner_headers)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def _ready(client, owner_headers, business, monkeypatch, n=45):
    _fake(monkeypatch, [_items(n)])
    _budget(uuid.UUID(business["id"]))
    series = _series(client, owner_headers, business)
    response = _generate(client, owner_headers, series["id"])
    assert response.status_code in (200, 202), response.text
    return series


def test_plan_starts_with_ibrahim_and_is_ordered(client, owner_headers, business, monkeypatch):
    series = _ready(client, owner_headers, business, monkeypatch)
    assert [i["position"] for i in _plan(client, owner_headers, series["id"])] == list(range(1, 46))
    got = client.get(f"/api/v1/films/series/{series['id']}/plan", headers=owner_headers).json()
    assert got["plan_status"] == "needs_approval"
    assert len(prompts) == 1
    for needle in ("Ibrahim", "Ka'bah", "Qashashul Anbiya", "Ar-Rahiq Al-Makhtum"):
        assert needle in prompts[0]


def test_too_short_plan_is_reasked_then_fails(client, owner_headers, business, monkeypatch):
    calls = _fake(monkeypatch, [_items(10)])
    _budget(uuid.UUID(business["id"]))
    series = _series(client, owner_headers, business)
    _generate(client, owner_headers, series["id"])
    assert calls["n"] == 3
    assert "10" in prompts[1] and "rejected" in prompts[1]
    got = client.get(f"/api/v1/films/series/{series['id']}/plan", headers=owner_headers).json()
    assert got["plan_status"] == "draft_failed" and got["plan_error"]
    assert got["items"] == []


def test_no_free_model_configured_fails_without_calling_the_llm(client, owner_headers, business, monkeypatch):
    calls = _fake(monkeypatch, [_items(45)])
    monkeypatch.setattr(settings, "visual_planning_provider", "")
    _budget(uuid.UUID(business["id"]))
    series = _series(client, owner_headers, business)
    _generate(client, owner_headers, series["id"])
    assert calls["n"] == 0
    got = client.get(f"/api/v1/films/series/{series['id']}/plan", headers=owner_headers).json()
    assert got["plan_status"] == "draft_failed" and "VISUAL_PLANNING_PROVIDER" in got["plan_error"]


def test_free_json_call_never_uses_the_agent_model(monkeypatch):
    from app.core.errors import ValidationError
    from app.services.film_llm import free_json_call

    called: list = []
    monkeypatch.setattr(ContentFactory, "_visual_planners", lambda self: [{}])
    monkeypatch.setattr(ContentFactory, "_run_llm", lambda self, **kw: called.append(kw))
    db = SessionLocal()
    try:
        with pytest.raises(ValidationError, match="VISUAL_PLANNING_PROVIDER"):
            free_json_call(db, None, system="s", prompt="p", max_tokens=10)
    finally:
        db.close()
    assert called == []


def test_move_and_delete_keep_positions_contiguous(client, owner_headers, business, monkeypatch):
    series = _ready(client, owner_headers, business, monkeypatch)
    items = _plan(client, owner_headers, series["id"])
    moved = client.post(
        f"/api/v1/films/plan-items/{items[9]['id']}/move", headers=owner_headers, json={"position": 2}
    )
    assert moved.status_code == 200, moved.text
    after = _plan(client, owner_headers, series["id"])
    assert [i["position"] for i in after] == list(range(1, 46))
    assert after[1]["title"] == "Episode 10" and after[2]["title"] == "Episode 2"

    deleted = client.delete(f"/api/v1/films/plan-items/{items[0]['id']}", headers=owner_headers)
    assert deleted.status_code in (200, 204)
    after = _plan(client, owner_headers, series["id"])
    assert [i["position"] for i in after] == list(range(1, 45))
    assert after[0]["title"] == "Episode 10"

    added = client.post(
        f"/api/v1/films/series/{series['id']}/plan-items",
        headers=owner_headers,
        json={"after_position": 1, "title": "Baru", "summary": "x"},
    )
    assert added.status_code in (200, 201), added.text
    after = _plan(client, owner_headers, series["id"])
    assert [i["position"] for i in after] == list(range(1, 46))
    assert after[1]["title"] == "Baru"


def test_editing_an_approved_plan_needs_approval_again(client, owner_headers, business, monkeypatch):
    series = _ready(client, owner_headers, business, monkeypatch)
    approve = client.post(f"/api/v1/films/series/{series['id']}/plan/approve", headers=owner_headers)
    assert approve.status_code == 200, approve.text
    assert approve.json()["plan_status"] == "approved"
    item = _plan(client, owner_headers, series["id"])[0]
    edit = client.patch(f"/api/v1/films/plan-items/{item['id']}", headers=owner_headers, json={"title": "Baru"})
    assert edit.status_code == 200, edit.text
    got = client.get(f"/api/v1/films/series/{series['id']}/plan", headers=owner_headers).json()
    assert got["plan_status"] == "needs_approval"
    assert got["items"][0]["title"] == "Baru"
    # not approved yet: cannot approve twice, but can approve again from needs_approval
    again = client.post(f"/api/v1/films/series/{series['id']}/plan/approve", headers=owner_headers)
    assert again.status_code == 200
    twice = client.post(f"/api/v1/films/series/{series['id']}/plan/approve", headers=owner_headers)
    assert twice.status_code == 422


def test_items_with_episodes_are_locked(client, owner_headers, business, monkeypatch):
    series = _ready(client, owner_headers, business, monkeypatch)
    items = _plan(client, owner_headers, series["id"])
    db = SessionLocal()
    try:
        row = db.get(FilmPlanItem, uuid.UUID(items[0]["id"]))
        row.episode_id = uuid.uuid4()
        db.commit()
    finally:
        db.close()
    assert client.delete(f"/api/v1/films/plan-items/{items[0]['id']}", headers=owner_headers).status_code == 422
    moved = client.post(f"/api/v1/films/plan-items/{items[0]['id']}/move", headers=owner_headers, json={"position": 5})
    assert moved.status_code == 422
    # others cannot be moved in front of a locked item
    into = client.post(f"/api/v1/films/plan-items/{items[5]['id']}/move", headers=owner_headers, json={"position": 1})
    assert into.status_code == 422
    # regenerating a used plan is refused
    assert _generate(client, owner_headers, series["id"]).status_code == 422


def test_approving_the_plan_starts_episode_one(client, owner_headers, business, monkeypatch):
    series = _ready(client, owner_headers, business, monkeypatch)
    assert client.post(f"/api/v1/films/series/{series['id']}/plan/approve", headers=owner_headers).status_code == 200
    listing = client.get(f"/api/v1/films/series?business_id={business['id']}", headers=owner_headers).json()
    assert len(listing[0]["episodes"]) == 1


def _fake_by_model(monkeypatch, behaviour):
    """behaviour(model) returns a reply dict or raises."""
    _fake(monkeypatch, [_items(45)])
    monkeypatch.setattr(settings, "visual_planning_fallback_models", "backup-model")
    used: list[str] = []

    def fake_llm(self, **kwargs):
        used.append(kwargs["model"])
        reply = behaviour(kwargs["model"])

        class Result:
            @staticmethod
            def try_json():
                return reply

        return Result(), None

    monkeypatch.setattr(ContentFactory, "_run_llm", fake_llm)
    return used


def test_busy_first_model_falls_back_to_the_next(client, owner_headers, business, monkeypatch):
    from app.core.errors import ProviderBusyError

    def behaviour(model):
        if model == "free-model":
            raise ProviderBusyError("busy until 14:00")
        return _items(45)

    used = _fake_by_model(monkeypatch, behaviour)
    _budget(uuid.UUID(business["id"]))
    series = _series(client, owner_headers, business)
    _generate(client, owner_headers, series["id"])
    assert used == ["free-model", "backup-model"]
    got = client.get(f"/api/v1/films/series/{series['id']}/plan", headers=owner_headers).json()
    assert got["plan_status"] == "needs_approval" and len(got["items"]) == 45


def test_all_models_busy_reports_the_first_busy_error(client, owner_headers, business, monkeypatch):
    from app.core.errors import ProviderBusyError

    def behaviour(model):
        raise ProviderBusyError("first busy until 14:00" if model == "free-model" else "second busy until 15:00")

    _fake_by_model(monkeypatch, behaviour)
    _budget(uuid.UUID(business["id"]))
    series = _series(client, owner_headers, business)
    _generate(client, owner_headers, series["id"])
    got = client.get(f"/api/v1/films/series/{series['id']}/plan", headers=owner_headers).json()
    assert got["plan_status"] == "draft_failed"
    assert "until 14:00" in got["plan_error"] and "15:00" not in got["plan_error"]
    assert got["items"] == []


def test_unreadable_reply_is_reasked_then_succeeds(client, owner_headers, business, monkeypatch):
    calls = _fake(monkeypatch, [["not", "an", "object"], _items(45)])
    _budget(uuid.UUID(business["id"]))
    series = _series(client, owner_headers, business)
    _generate(client, owner_headers, series["id"])
    assert calls["n"] == 2 and "tidak bisa dibaca" in prompts[1]
    got = client.get(f"/api/v1/films/series/{series['id']}/plan", headers=owner_headers).json()
    assert got["plan_status"] == "needs_approval"


def test_unreadable_replies_fail_after_two_reasks(client, owner_headers, business, monkeypatch):
    calls = _fake(monkeypatch, ["garbage"])
    _budget(uuid.UUID(business["id"]))
    series = _series(client, owner_headers, business)
    _generate(client, owner_headers, series["id"])
    assert calls["n"] == 3
    got = client.get(f"/api/v1/films/series/{series['id']}/plan", headers=owner_headers).json()
    assert got["plan_status"] == "draft_failed" and got["items"] == []


def test_a_stuck_drafting_series_can_be_regenerated(client, owner_headers, business, monkeypatch):
    from app.models.film import FilmSeries

    _fake(monkeypatch, [_items(45)])
    _budget(uuid.UUID(business["id"]))
    series = _series(client, owner_headers, business)
    db = SessionLocal()
    try:
        db.get(FilmSeries, uuid.UUID(series["id"])).plan_status = "drafting"
        db.commit()
    finally:
        db.close()
    _generate(client, owner_headers, series["id"])
    got = client.get(f"/api/v1/films/series/{series['id']}/plan", headers=owner_headers).json()
    assert got["plan_status"] == "needs_approval"


def test_timed_out_first_model_falls_back_to_the_next(monkeypatch):
    import httpx

    from app.core.errors import ExternalServiceError
    from app.services.film_llm import free_json_call

    monkeypatch.setattr(settings, "visual_planning_provider", "gemini")
    monkeypatch.setattr(settings, "visual_planning_model", "slow-model")
    monkeypatch.setattr(settings, "visual_planning_fallback_models", "fast-model")
    monkeypatch.setattr("app.services.ai.provider_is_configured", lambda *a, **k: True)
    used: list[str] = []

    def fake_llm(self, **kwargs):
        used.append(kwargs["model"])
        if kwargs["model"] == "slow-model":
            try:
                raise httpx.ReadTimeout("The read operation timed out")
            except httpx.ReadTimeout as exc:
                raise ExternalServiceError("AI provider request failed: timed out") from exc

        class Result:
            @staticmethod
            def try_json():
                return {"ok": True}

        return Result(), None

    monkeypatch.setattr(ContentFactory, "_run_llm", fake_llm)
    db = SessionLocal()
    try:
        assert free_json_call(db, object(), system="s", prompt="p", max_tokens=10) == {"ok": True}
    finally:
        db.close()
    assert used == ["slow-model", "fast-model"]
