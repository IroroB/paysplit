"""
Shared pytest fixtures.

Uses an in-memory SQLite database for speed. Provider dependencies are
overridden with mock implementations so no real HTTP calls are made.
"""
import asyncio
from typing import AsyncGenerator

import pytest
import pytest_asyncio
from fakeredis.aioredis import FakeRedis
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.enums import KYCStatus, VirtualAccountStatus
from app.core.security import create_access_token, create_admin_access_token, hash_password
from app.database import Base, get_db
from app.main import app
from app.modules.admin.models import Admin
from app.modules.users.models import KYCRecord, User, VirtualAccount
from app.providers.mock_kyc import MockKYCProvider
from app.providers.mock_payout import MockPayoutProvider
from app.providers.mock_virtual_account import MockVirtualAccountProvider
from app.redis_client import get_redis

# ── Test database (SQLite in-memory) ─────────────────────────
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"

test_engine = create_async_engine(TEST_DATABASE_URL, echo=False)
TestSessionLocal = async_sessionmaker(
    bind=test_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
    autocommit=False,
)


async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
    async with TestSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def override_get_redis():
    return FakeRedis(decode_responses=True)


# ── Provider overrides ────────────────────────────────────────
from app.providers.provider_factory import (
    get_kyc_provider,
    get_payout_provider,
    get_virtual_account_provider,
)

app.dependency_overrides[get_db] = override_get_db
app.dependency_overrides[get_redis] = override_get_redis
app.dependency_overrides[get_kyc_provider] = lambda: MockKYCProvider()
app.dependency_overrides[get_virtual_account_provider] = lambda: MockVirtualAccountProvider()
app.dependency_overrides[get_payout_provider] = lambda: MockPayoutProvider()


@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="function")
async def db() -> AsyncGenerator[AsyncSession, None]:
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with TestSessionLocal() as session:
        yield session
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture(scope="function")
async def client() -> AsyncGenerator[AsyncClient, None]:
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


# ── User factory helpers ──────────────────────────────────────

async def make_user(
    db: AsyncSession,
    email: str = "test@example.com",
    first_name: str = "Test",
    last_name: str = "User",
    email_verified: bool = True,
    kyc_status: KYCStatus = KYCStatus.NOT_STARTED,
    with_kyc_record: bool = True,
    with_virtual_account: bool = False,
) -> User:
    user = User(
        first_name=first_name,
        last_name=last_name,
        email=email,
        hashed_password=hash_password("Password1"),
        email_verified=email_verified,
        kyc_status=kyc_status,
        country_code="NG",
        phone_number="+2348012345678",
    )
    db.add(user)
    await db.flush()

    if with_kyc_record:
        kyc = KYCRecord(user_id=user.id)
        db.add(kyc)

    if with_virtual_account:
        va = VirtualAccount(
            user_id=user.id,
            account_number="1234567890",
            account_name=f"{first_name.upper()} {last_name.upper()}",
            bank_name="Wema Bank",
            bank_code="035",
            provider_reference="mock-provider-ref",
            status=VirtualAccountStatus.ACTIVE,
        )
        db.add(va)

    await db.commit()
    await db.refresh(user)
    return user


async def make_eligible_user(db: AsyncSession, email: str = "eligible@example.com") -> User:
    return await make_user(
        db, email=email,
        kyc_status=KYCStatus.APPROVED,
        with_virtual_account=True,
    )


async def make_admin(
    db: AsyncSession,
    email: str = "admin@paysplit.com",
) -> Admin:
    admin = Admin(
        first_name="Admin",
        last_name="User",
        email=email,
        hashed_password=hash_password("AdminPass1"),
        is_active=True,
    )
    db.add(admin)
    await db.commit()
    await db.refresh(admin)
    return admin


def auth_headers(user_id: str) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user_id)}"}


def admin_auth_headers(admin_id: str) -> dict:
    return {"Authorization": f"Bearer {create_admin_access_token(admin_id)}"}
