"""Integration tests for the wallet endpoints."""
import pytest
from tests.conftest import auth_headers, make_eligible_user, make_user
from app.core.enums import KYCStatus


@pytest.mark.asyncio
async def test_create_wallet_verified_user(client, db):
    user = await make_user(db, email="wallet@example.com")
    resp = await client.post(
        "/api/v1/wallets/",
        json={"name": "Savings", "category": "savings"},
        headers=auth_headers(user.id),
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == "Savings"
    assert data["cached_balance_kobo"] == 0
    assert data["has_split_rule"] is False


@pytest.mark.asyncio
async def test_create_wallet_requires_verified_email(client, db):
    user = await make_user(db, email="unverified@example.com", email_verified=False)
    resp = await client.post(
        "/api/v1/wallets/",
        json={"name": "Savings", "category": "savings"},
        headers=auth_headers(user.id),
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_list_wallets(client, db):
    user = await make_user(db, email="list@example.com")
    # Create two wallets
    for name in ["Savings", "Emergency"]:
        await client.post(
            "/api/v1/wallets/",
            json={"name": name, "category": "savings"},
            headers=auth_headers(user.id),
        )
    resp = await client.get("/api/v1/wallets/", headers=auth_headers(user.id))
    assert resp.status_code == 200
    assert len(resp.json()) == 2


@pytest.mark.asyncio
async def test_wallet_with_target_shows_progress(client, db):
    user = await make_user(db, email="target@example.com")
    resp = await client.post(
        "/api/v1/wallets/",
        json={"name": "Goal", "category": "savings", "target_amount_kobo": 1_000_000_00},
        headers=auth_headers(user.id),
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["target_amount_kobo"] == 1_000_000_00
    # Balance is 0 so progress is 0%
    assert data["target_progress_percent"] == 0.0


@pytest.mark.asyncio
async def test_delete_wallet_with_zero_balance(client, db):
    user = await make_user(db, email="delete@example.com")
    create_resp = await client.post(
        "/api/v1/wallets/",
        json={"name": "ToDelete", "category": "savings"},
        headers=auth_headers(user.id),
    )
    wallet_id = create_resp.json()["id"]
    resp = await client.delete(f"/api/v1/wallets/{wallet_id}", headers=auth_headers(user.id))
    assert resp.status_code == 204


@pytest.mark.asyncio
async def test_move_to_salary_requires_eligible_user(client, db):
    # User without salary account cannot move funds
    user = await make_user(
        db, email="ineligible@example.com",
        kyc_status=KYCStatus.APPROVED,
        with_virtual_account=False,
    )
    create_resp = await client.post(
        "/api/v1/wallets/",
        json={"name": "Savings", "category": "savings"},
        headers=auth_headers(user.id),
    )
    wallet_id = create_resp.json()["id"]
    resp = await client.post(
        f"/api/v1/wallets/{wallet_id}/move-to-salary",
        json={"amount_kobo": 1000},
        headers=auth_headers(user.id),
    )
    assert resp.status_code == 403
