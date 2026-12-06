from __future__ import annotations

from datetime import datetime, timezone


def _current_month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def test_deterministic_task_executes_without_ai_provider(client, business, owner_headers):
    created = client.post(
        f"/api/v1/businesses/{business['id']}/tasks",
        headers=owner_headers,
        json={"title": "Budget check", "task_type": "budget_check"},
    )
    assert created.status_code == 201, created.text
    task_id = created.json()["id"]
    executed = client.post(f"/api/v1/tasks/{task_id}/execute", headers=owner_headers)
    assert executed.status_code == 200, executed.text
    assert executed.json()["status"] == "completed"
    detail = client.get(f"/api/v1/tasks/{task_id}", headers=owner_headers)
    assert detail.status_code == 200
    assert detail.json()["output"]["summary"]


def test_ai_task_without_budget_creates_approval(client, business, owner_headers):
    created = client.post(
        f"/api/v1/businesses/{business['id']}/tasks",
        headers=owner_headers,
        json={
            "title": "Write a strategy memo",
            "task_type": "strategy",
            "input": {"objective": "Test budget gating"},
        },
    )
    task_id = created.json()["id"]
    executed = client.post(f"/api/v1/tasks/{task_id}/execute", headers=owner_headers)
    assert executed.status_code == 200
    assert executed.json()["status"] == "awaiting_approval"

    approvals = client.get(
        f"/api/v1/businesses/{business['id']}/approvals", headers=owner_headers
    )
    assert approvals.status_code == 200
    pending = [a for a in approvals.json() if a["task_id"] == task_id]
    assert len(pending) == 1
    assert pending[0]["action_type"] == "budget_override"

    decided = client.post(
        f"/api/v1/approvals/{pending[0]['id']}/decide",
        headers=owner_headers,
        json={"decision": "approved", "note": "Approved for test"},
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "approved"

    task = client.get(f"/api/v1/tasks/{task_id}", headers=owner_headers)
    assert task.status_code == 200
    assert task.json()["status"] in {"blocked", "failed"}
    assert "provider" in (task.json()["error"] or "").lower()


def test_research_requires_provider_even_with_budget(client, business, owner_headers):
    budget = client.put(
        f"/api/v1/businesses/{business['id']}/budgets",
        headers=owner_headers,
        json={
            "month": _current_month(),
            "total_amount": "10",
            "ai_budget": "5",
            "content_budget": "3",
            "ads_budget": "2",
        },
    )
    assert budget.status_code == 200, budget.text
    response = client.post(
        f"/api/v1/businesses/{business['id']}/research/projects",
        headers=owner_headers,
        json={
            "title": "Test market research",
            "objective": "Assess demand for a test product",
            "research_type": "market",
            "run_now": True,
        },
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["task_status"] == "blocked"
    assert payload["report"] is None
    assert "provider" in payload["task_error"].lower()


def test_weekly_executive_report_workflow_completes(client, business, owner_headers):
    workflows = client.get(
        f"/api/v1/businesses/{business['id']}/workflows", headers=owner_headers
    ).json()
    workflow = next(w for w in workflows if w["workflow_type"] == "weekly_executive_report")
    run = client.post(
        f"/api/v1/workflows/{workflow['id']}/run",
        headers=owner_headers,
        json={"input": {}},
    )
    assert run.status_code == 200, run.text
    assert run.json()["status"] == "completed"
    tasks = client.get(
        f"/api/v1/businesses/{business['id']}/tasks",
        headers=owner_headers,
        params={"workflow_run_id": run.json()["id"]},
    )
    assert tasks.status_code == 200
    assert len(tasks.json()) == 1
    assert tasks.json()[0]["status"] == "completed"


def test_fractional_ai_costs_accumulate_in_budget(client, owner_headers, business):
    """Cheap-model calls cost fractions of a cent; they must not round to zero."""
    from decimal import Decimal

    from app.core.database import SessionLocal
    from app.services.budget import BudgetService

    month = BudgetService.current_month()
    response = client.put(
        f"/api/v1/businesses/{business['id']}/budgets",
        headers=owner_headers,
        json={"month": month, "total_amount": "5", "ai_budget": "4"},
    )
    assert response.status_code == 200, response.text
    db = SessionLocal()
    try:
        import uuid as _uuid

        service = BudgetService(db)
        for _ in range(3):
            service.record_ai_spend(_uuid.UUID(business["id"]), Decimal("0.000554"), reason="test")
        budget = service.get_budget(_uuid.UUID(business["id"]))
        assert budget.ai_spent == Decimal("0.001662")
    finally:
        db.close()
