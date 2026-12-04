from __future__ import annotations

import os
import tempfile
import uuid

import pytest

_TEST_DIR = tempfile.mkdtemp(prefix="karyawan-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DIR}/test.db"
os.environ["APP_ENV"] = "test"
os.environ["APP_SECRET_KEY"] = "test-secret-key-for-pytest-only-0123456789"
os.environ["APP_RATE_LIMIT_PER_MINUTE"] = "10000"
os.environ["CELERY_TASK_ALWAYS_EAGER"] = "true"
os.environ["AUTONOMY_ENABLED"] = "false"
os.environ["FIRST_OWNER_EMAIL"] = "owner@example.com"
os.environ["FIRST_OWNER_PASSWORD"] = "TestPass123!"
os.environ["FIRST_OWNER_NAME"] = "Test Owner"
for _key in (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GOOGLE_GEMINI_API_KEY",
    "WEB_SEARCH_API_KEY",
    "YOUTUBE_CLIENT_ID",
    "YOUTUBE_CLIENT_SECRET",
    "META_APP_ID",
    "META_APP_SECRET",
    "TIKTOK_CLIENT_KEY",
    "TIKTOK_CLIENT_SECRET",
    "X_CLIENT_ID",
    "X_CLIENT_SECRET",
    "PINTEREST_CLIENT_ID",
    "PINTEREST_CLIENT_SECRET",
):
    os.environ[_key] = ""

from fastapi.testclient import TestClient

from app.core.rate_limit import reset_rate_limiter
from app.main import app


@pytest.fixture(scope="session")
def client():
    reset_rate_limiter()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def owner_headers(client):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@example.com", "password": "TestPass123!"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def business(client, owner_headers):
    response = client.post(
        "/api/v1/businesses",
        headers=owner_headers,
        json={
            "name": f"Test Business {uuid.uuid4().hex[:8]}",
            "description": "Pytest business",
            "niche": "testing",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def other_user(client, owner_headers):
    email = f"user-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/v1/users",
        headers=owner_headers,
        json={
            "email": email,
            "password": "OtherPass123!",
            "full_name": "Other User",
            "role_names": ["viewer"],
        },
    )
    assert response.status_code == 201, response.text
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "OtherPass123!"})
    assert login.status_code == 200, login.text
    other_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    return {"user": response.json(), "headers": other_headers, "email": email}
