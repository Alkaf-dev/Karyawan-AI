from __future__ import annotations


def test_login_rejects_bad_password(client):
    response = client.post(
        "/api/v1/auth/login", json={"email": "owner@example.com", "password": "WrongPass123!"}
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentication_error"


def test_me_requires_token(client):
    assert client.get("/api/v1/auth/me").status_code == 401


def test_managed_postgres_url_normalized():
    from app.core.config import Settings

    settings = Settings(database_url="postgres://user:pass@db:5432/app")
    assert settings.effective_database_url == "postgresql+psycopg://user:pass@db:5432/app"


def test_profile_update(client, owner_headers):
    response = client.patch(
        "/api/v1/users/me", headers=owner_headers, json={"full_name": "Updated Owner"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["full_name"] == "Updated Owner"
    assert response.json()["email"] == "owner@example.com"


def test_cross_tenant_access_is_hidden(client, business, other_user):
    response = client.get(f"/api/v1/businesses/{business['id']}", headers=other_user["headers"])
    assert response.status_code == 404

    write_attempt = client.post(
        f"/api/v1/businesses/{business['id']}/tasks",
        headers=other_user["headers"],
        json={"title": "Unauthorized task", "task_type": "budget_check"},
    )
    assert write_attempt.status_code == 404


def test_member_gain_read_only_access(client, business, other_user, owner_headers):
    first = client.get(f"/api/v1/businesses/{business['id']}", headers=other_user["headers"])
    assert first.status_code == 404
    added = client.post(
        f"/api/v1/businesses/{business['id']}/members",
        headers=owner_headers,
        json={"user_id": other_user["user"]["id"], "member_role": "viewer"},
    )
    assert added.status_code == 201, added.text
    allowed = client.get(f"/api/v1/businesses/{business['id']}", headers=other_user["headers"])
    assert allowed.status_code == 200
    denied = client.post(
        f"/api/v1/businesses/{business['id']}/tasks",
        headers=other_user["headers"],
        json={"title": "Viewer task", "task_type": "budget_check"},
    )
    assert denied.status_code == 403


def test_business_setup_seeds_workforce_and_workflows(client, business, owner_headers):
    agents = client.get(
        "/api/v1/agents", headers=owner_headers, params={"business_id": business["id"]}
    )
    assert agents.status_code == 200
    assert len(agents.json()) >= 40

    workflows = client.get(
        f"/api/v1/businesses/{business['id']}/workflows", headers=owner_headers
    )
    assert workflows.status_code == 200
    types = {workflow["workflow_type"] for workflow in workflows.json()}
    assert {"weekly_executive_report", "youtube_video_pipeline"}.issubset(types)
