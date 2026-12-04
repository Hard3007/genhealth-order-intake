from __future__ import annotations

import logging

from fastapi.testclient import TestClient


def test_unhandled_exception_returns_generic_500_without_details(app, caplog):
    def boom():
        raise RuntimeError("patient Marie Curie DOB 1900-12-05 broke something")

    app.add_api_route("/boom", boom)
    with TestClient(app, raise_server_exceptions=False) as c, caplog.at_level(logging.ERROR, logger="app.errors"):
        r = c.get("/boom")
    assert r.status_code == 500
    assert r.json() == {"detail": "Internal server error"}
    assert "Traceback" not in r.text and "Marie" not in r.text
    assert "RuntimeError" in caplog.text
    assert "Marie" not in caplog.text and "1900" not in caplog.text  # message (possible PHI) not logged


def test_validation_errors_do_not_echo_input(anon_client):
    r = anon_client.post("/auth/register", json={"email": "a@example.com", "password": "short-pw"[:5]})
    assert r.status_code == 422
    assert "short" not in r.text
    assert r.json()["detail"][0]["loc"] == ["body", "password"]


def test_http_errors_unchanged(client):
    assert client.get("/orders/12345").json() == {"detail": "Order not found"}


def test_empty_env_vars_fall_back_to_defaults(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("ANTHROPIC_MODEL", "")
    monkeypatch.setenv("MAX_PAGES", "")
    s = Settings()
    assert s.database_url.startswith("sqlite:///")
    assert s.anthropic_model == "claude-sonnet-5-5"
    assert s.max_pages == 50


def test_default_database_location_does_not_depend_on_cwd(monkeypatch, tmp_path):
    from app.config import BACKEND_DIR, Settings

    monkeypatch.delenv("DATABASE_URL", raising=False)
    urls = set()
    for cwd in (tmp_path, BACKEND_DIR, BACKEND_DIR.parent):
        monkeypatch.chdir(cwd)
        urls.add(Settings().database_url)
    assert urls == {f"sqlite:///{BACKEND_DIR / 'orders.db'}"}


def test_relative_sqlite_url_is_anchored_to_repo_root(monkeypatch, tmp_path):
    from app.config import REPO_ROOT, Settings, resolve_database_url

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///backend/custom.db")
    assert Settings().database_url == f"sqlite:///{REPO_ROOT / 'backend' / 'custom.db'}"
    assert resolve_database_url("sqlite:////data/orders.db") == "sqlite:////data/orders.db"  # absolute kept
    assert resolve_database_url("sqlite:///:memory:") == "sqlite:///:memory:"
    assert resolve_database_url("postgresql://u@h/db") == "postgresql://u@h/db"
