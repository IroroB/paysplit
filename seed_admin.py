"""
Create or update the initial admin account.

Usage (venv activated):
    python seed_admin.py <email> <password>

Example:
    python seed_admin.py admin@paysplit.com AdminPass1

Runs against DATABASE_URL from .env.
"""
import asyncio
import sys

from sqlalchemy import select

from app.core.enums import AdminRole
from app.core.security import hash_password
from app.database import AsyncSessionLocal
from app.modules.admin.models import Admin


async def seed(email: str, password: str) -> None:
    if len(password) < 8:
        print("Password must be at least 8 characters.")
        sys.exit(1)

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Admin).where(Admin.email == email.lower()))
        admin = result.scalar_one_or_none()

        if admin is None:
            admin = Admin(
                first_name="Platform",
                last_name="Admin",
                email=email.lower(),
                hashed_password=hash_password(password),
                role=AdminRole.SUPER_ADMIN,
                is_active=True,
            )
            db.add(admin)
            await db.commit()
            print(f"Admin created: {email} (id={admin.id})")
        else:
            admin.hashed_password = hash_password(password)
            db.add(admin)
            await db.commit()
            print(f"Admin password updated: {email}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python seed_admin.py <email> <password>")
        sys.exit(1)
    asyncio.run(seed(sys.argv[1], sys.argv[2]))
