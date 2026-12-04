from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

PASSWORD = "correct-horse-battery"


@pytest.fixture()
def settings(tmp_path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        jwt_secret="test-secret-at-least-32-bytes-long-xx",
        bcrypt_rounds=4,
        cors_origins=["http://localhost:5173"],
        anthropic_api_key="",  # tests never use a real key (the repo .env may set one)
    )


@pytest.fixture()
def app(settings):
    application = create_app(settings)
    yield application
    application.state.engine.dispose()


def register_and_login(client: TestClient, email: str, password: str = PASSWORD) -> dict[str, str]:
    r = client.post("/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    r = client.post("/auth/login", data={"username": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture()
def anon_client(app) -> TestClient:
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def client(app) -> TestClient:
    """Client authenticated as user A (alice@example.com)."""
    with TestClient(app) as c:
        c.headers.update(register_and_login(c, "alice@example.com"))
        yield c


@pytest.fixture()
def other_client(app, client) -> TestClient:
    """Client authenticated as user B (bob@example.com), same app and database."""
    with TestClient(app) as c:
        c.headers.update(register_and_login(c, "bob@example.com"))
        yield c
