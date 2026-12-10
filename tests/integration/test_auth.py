"""Integration tests for auth endpoints."""
import pytest
from tests.conftest import make_user


@pytest.mark.asyncio
async def test_register_returns_201(client):
    resp = await client.post("/api/v1/auth/register", json={
        "first_name": "John",
        "last_name": "Doe",
        "email": "john@example.com",
        "password": "Password1",
        "confirm_password": "Password1",
    })
    assert resp.status_code == 201
    data = resp.json()
    assert data["email"] == "john@example.com"
    assert data["email_verified"] is False


@pytest.mark.asyncio
async def test_register_duplicate_email_returns_409(client):
    payload = {
        "first_name": "John", "last_name": "Doe",
        "email": "dup@example.com",
        "password": "Password1", "confirm_password": "Password1",
    }
    await client.post("/api/v1/auth/register", json=payload)
    resp = await client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 409
    assert resp.json()["error_code"] == "DUPLICATE_EMAIL"


@pytest.mark.asyncio
async def test_register_password_mismatch_returns_422(client):
    resp = await client.post("/api/v1/auth/register", json={
        "first_name": "John", "last_name": "Doe",
        "email": "mismatch@example.com",
        "password": "Password1", "confirm_password": "Password2",
    })
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_register_weak_password_returns_422(client):
    resp = await client.post("/api/v1/auth/register", json={
        "first_name": "John", "last_name": "Doe",
        "email": "weak@example.com",
        "password": "weak", "confirm_password": "weak",
    })
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_login_unverified_returns_403(client, db):
    await make_user(db, email="unverified@example.com", email_verified=False)
    resp = await client.post("/api/v1/auth/login", json={
        "email": "unverified@example.com", "password": "Password1",
    })
    assert resp.status_code == 403
    assert resp.json()["error_code"] == "EMAIL_NOT_VERIFIED"


@pytest.mark.asyncio
async def test_login_verified_returns_tokens(client, db):
    await make_user(db, email="verified@example.com", email_verified=True)
    resp = await client.post("/api/v1/auth/login", json={
        "email": "verified@example.com", "password": "Password1",
    })
    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["token_type"] == "bearer"


@pytest.mark.asyncio
async def test_login_wrong_password_returns_401(client, db):
    await make_user(db, email="user@example.com", email_verified=True)
    resp = await client.post("/api/v1/auth/login", json={
        "email": "user@example.com", "password": "WrongPass1",
    })
    assert resp.status_code == 401
    assert resp.json()["error_code"] == "INVALID_CREDENTIALS"


@pytest.mark.asyncio
async def test_get_me_requires_auth(client):
    resp = await client.get("/api/v1/auth/me")
    # Missing bearer token → 401 Unauthorized
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_get_me_returns_user(client, db):
    from tests.conftest import auth_headers
    user = await make_user(db, email="me@example.com")
    resp = await client.get("/api/v1/auth/me", headers=auth_headers(user.id))
    assert resp.status_code == 200
    assert resp.json()["email"] == "me@example.com"


@pytest.mark.asyncio
async def test_refresh_tokens(client, db):
    from tests.conftest import auth_headers
    from app.core.security import create_refresh_token

    user = await make_user(db, email="refresh@example.com")
    refresh_token = create_refresh_token(user.id)
    resp = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert resp.status_code == 200
    assert "access_token" in resp.json()
