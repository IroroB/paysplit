"""Integration tests for admin endpoints."""
import pytest
from tests.conftest import admin_auth_headers, auth_headers, make_admin, make_eligible_user, make_user


@pytest.mark.asyncio
async def test_admin_login_returns_token(client, db):
    await make_admin(db, email="admin@paysplit.com")
    resp = await client.post("/api/v1/admin/auth/login", json={
        "email": "admin@paysplit.com",
        "password": "AdminPass1",
    })
    assert resp.status_code == 200
    assert "access_token" in resp.json()


@pytest.mark.asyncio
async def test_admin_login_wrong_password(client, db):
    await make_admin(db, email="admin2@paysplit.com")
    resp = await client.post("/api/v1/admin/auth/login", json={
        "email": "admin2@paysplit.com",
        "password": "WrongPass1",
    })
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_customer_token_rejected_on_admin_route(client, db):
    user = await make_user(db, email="customer@example.com")
    resp = await client.get("/api/v1/admin/stats", headers=auth_headers(user.id))
    # Admin route must reject user tokens
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_admin_stats_returns_counts(client, db):
    admin = await make_admin(db)
    await make_user(db, email="u1@example.com")
    await make_eligible_user(db, email="u2@example.com")

    resp = await client.get(
        "/api/v1/admin/stats",
        headers=admin_auth_headers(admin.id),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_users"] >= 2
    assert "verified_users" in data
    assert "total_salary_paid_kobo" in data


@pytest.mark.asyncio
async def test_admin_list_users(client, db):
    admin = await make_admin(db)
    await make_user(db, email="list1@example.com")
    await make_user(db, email="list2@example.com")

    resp = await client.get(
        "/api/v1/admin/users",
        headers=admin_auth_headers(admin.id),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] >= 2
    assert "eligible_for_pay_in" in data["items"][0]


@pytest.mark.asyncio
async def test_pay_in_requires_eligible_user(client, db):
    admin = await make_admin(db)
    # User without KYC approval
    user = await make_user(db, email="nkyc@example.com")

    resp = await client.post(
        "/api/v1/admin/pay-in",
        json={"user_id": user.id, "amount_kobo": 600_000_00},
        headers=admin_auth_headers(admin.id),
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_pay_in_eligible_user_executes_split(client, db):
    admin = await make_admin(db)
    user = await make_eligible_user(db, email="eligible-payin@example.com")

    resp = await client.post(
        "/api/v1/admin/pay-in",
        json={"user_id": user.id, "amount_kobo": 600_000_00},
        headers=admin_auth_headers(admin.id),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["user_id"] == user.id
    assert data["amount_kobo"] == 600_000_00
    assert "execution_id" in data
    assert "status" in data


@pytest.mark.asyncio
async def test_admin_get_user_detail(client, db):
    admin = await make_admin(db)
    user = await make_eligible_user(db, email="detail@example.com")

    resp = await client.get(
        f"/api/v1/admin/users/{user.id}",
        headers=admin_auth_headers(admin.id),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == user.id
    assert data["salary_account"] is not None


@pytest.mark.asyncio
async def test_admin_update_profile(client, db):
    admin = await make_admin(db)
    resp = await client.patch(
        "/api/v1/admin/settings",
        json={"first_name": "Updated", "phone_number": "+2348099999999"},
        headers=admin_auth_headers(admin.id),
    )
    assert resp.status_code == 200
    assert resp.json()["first_name"] == "Updated"
