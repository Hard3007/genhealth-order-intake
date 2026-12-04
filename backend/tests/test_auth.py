from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.security import JWT_ALGORITHM, create_access_token
from tests.conftest import PASSWORD

ORDER = {
    "patient_first_name": "Ada",
    "patient_last_name": "Lovelace",
    "patient_dob": "1980-12-10",
    "provider_name": "Grace Hopper",
    "provider_npi": "1234567893",
}


# --- registration -----------------------------------------------------------------


def test_register_returns_user_without_password(anon_client):
    r = anon_client.post("/auth/register", json={"email": "  New@Example.COM ", "password": PASSWORD})
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "new@example.com"
    assert set(body) == {"id", "email", "created_at"}


def test_register_duplicate_email_case_insensitive(anon_client):
    anon_client.post("/auth/register", json={"email": "dup@example.com", "password": PASSWORD})
    r = anon_client.post("/auth/register", json={"email": "DUP@example.com", "password": PASSWORD})
    assert r.status_code == 409


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "not-an-email", "password": PASSWORD},
        {"email": "a@example.com", "password": "short"},
        {"email": "a@example.com", "password": "é" * 37},  # 74 bytes > bcrypt's 72
        {"email": "a@example.com"},
    ],
)
def test_register_rejects_bad_input(anon_client, payload):
    assert anon_client.post("/auth/register", json=payload).status_code == 422


# --- login ------------------------------------------------------------------------


def test_login_success_and_me(anon_client):
    anon_client.post("/auth/register", json={"email": "me@example.com", "password": PASSWORD})
    r = anon_client.post("/auth/login", data={"username": "ME@example.com", "password": PASSWORD})
    assert r.status_code == 200
    token = r.json()
    assert token["token_type"] == "bearer"
    me = anon_client.get("/auth/me", headers={"Authorization": f"Bearer {token['access_token']}"})
    assert me.status_code == 200
    assert me.json()["email"] == "me@example.com"


def test_login_wrong_password(anon_client):
    anon_client.post("/auth/register", json={"email": "me@example.com", "password": PASSWORD})
    r = anon_client.post("/auth/login", data={"username": "me@example.com", "password": "wrong-password"})
    assert r.status_code == 401


def test_login_unknown_user_same_error(anon_client):
    r = anon_client.post("/auth/login", data={"username": "ghost@example.com", "password": PASSWORD})
    assert r.status_code == 401
    assert r.json()["detail"] == "Incorrect email or password"


# --- token checks -----------------------------------------------------------------


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_me_requires_token(anon_client):
    r = anon_client.get("/auth/me")
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"


def test_garbage_token_rejected(anon_client):
    assert anon_client.get("/auth/me", headers=_auth("not.a.jwt")).status_code == 401


def test_expired_token_rejected(anon_client, settings):
    r = anon_client.post("/auth/register", json={"email": "old@example.com", "password": PASSWORD})
    user_id = r.json()["id"]
    stale = create_access_token(user_id, settings, now=datetime.now(UTC) - timedelta(hours=2))
    assert anon_client.get("/auth/me", headers=_auth(stale)).status_code == 401


def test_token_signed_with_other_secret_rejected(anon_client):
    r = anon_client.post("/auth/register", json={"email": "x@example.com", "password": PASSWORD})
    now = datetime.now(UTC)
    forged = jwt.encode(
        {"sub": str(r.json()["id"]), "iat": now, "exp": now + timedelta(minutes=5)},
        "some-other-secret-that-is-32-bytes-long",
        algorithm=JWT_ALGORITHM,
    )
    assert anon_client.get("/auth/me", headers=_auth(forged)).status_code == 401


def test_unsigned_token_rejected(anon_client):
    r = anon_client.post("/auth/register", json={"email": "x@example.com", "password": PASSWORD})
    now = datetime.now(UTC)
    unsigned = jwt.encode(
        {"sub": str(r.json()["id"]), "iat": now, "exp": now + timedelta(minutes=5)},
        None,
        algorithm="none",
    )
    assert anon_client.get("/auth/me", headers=_auth(unsigned)).status_code == 401


def test_token_for_nonexistent_user_rejected(anon_client, settings):
    assert anon_client.get("/auth/me", headers=_auth(create_access_token(9999, settings))).status_code == 401


# --- orders require auth and are scoped to their owner ----------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [("get", "/orders"), ("post", "/orders"), ("get", "/orders/1"), ("patch", "/orders/1"), ("delete", "/orders/1")],
)
def test_order_routes_require_auth(anon_client, method, path):
    kwargs = {"json": {}} if method in ("post", "patch") else {}
    assert getattr(anon_client, method)(path, **kwargs).status_code == 401


def test_other_users_order_is_404_everywhere(client, other_client):
    oid = client.post("/orders", json=ORDER).json()["id"]

    assert other_client.get(f"/orders/{oid}").status_code == 404
    assert other_client.patch(f"/orders/{oid}", json={"provider_npi": None}).status_code == 404
    assert other_client.delete(f"/orders/{oid}").status_code == 404
    assert other_client.get("/orders").json() == []

    # Owner's order is untouched by the attempts above.
    still = client.get(f"/orders/{oid}")
    assert still.status_code == 200
    assert still.json()["provider_npi"] == "1234567893"


def test_lists_are_per_user(client, other_client):
    a = client.post("/orders", json=ORDER).json()["id"]
    b = other_client.post("/orders", json=ORDER).json()["id"]
    assert [o["id"] for o in client.get("/orders").json()] == [a]
    assert [o["id"] for o in other_client.get("/orders").json()] == [b]
