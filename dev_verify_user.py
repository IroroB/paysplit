"""
Dev utility: mark a user's email as verified directly in the local database.
Usage (venv activated):
    python dev_verify_user.py samson@example.com

Only works when APP_ENV=development. Never use in production.
"""
import asyncio
import sys

from sqlalchemy import select, update

from app.config import get_settings
from app.database import AsyncSessionLocal
from app.modules.users.models import User


async def verify(email: str) -> None:
    settings = get_settings()
    if settings.is_production:
        print("Refusing to run in production.")
        return

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.email == email.lower()))
        user = result.scalar_one_or_none()
        if user is None:
            print(f"No user found with email {email}")
            return
        user.email_verified = True
        db.add(user)
        await db.commit()
        print(f"Email verified for {email} (user_id={user.id})")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python dev_verify_user.py <email>")
        sys.exit(1)
    asyncio.run(verify(sys.argv[1]))
