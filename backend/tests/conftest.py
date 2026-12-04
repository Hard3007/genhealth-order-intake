from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture()
def settings(tmp_path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        jwt_secret="test-secret-at-least-32-bytes-long-xx",
        bcrypt_rounds=4,
        cors_origins=["http://localhost:5173"],
    )


@pytest.fixture()
def app(settings):
    application = create_app(settings)
    yield application
    application.state.engine.dispose()


@pytest.fixture()
def client(app) -> TestClient:
    with TestClient(app) as c:
        yield c
