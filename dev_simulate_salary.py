"""
Dev utility: simulate a salary credit webhook for a user.
Bypasses provider signature validation and calls the split engine directly.

Usage:
    python dev_simulate_salary.py <email> <amount_naira>

Example:
    python dev_simulate_salary.py samson@example.com 600000

Only works when APP_ENV=development or USE_MOCK_PROVIDERS=true.
"""
import asyncio
import sys
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from app.config import get_settings
from app.database import AsyncSessionLocal
from app.modules.split_engine.service import handle_salary_webhook
from app.modules.users.models import User


async def simulate(email: str, amount_naira: float) -> None:
    settings = get_settings()
    if settings.is_production:
        print("Refusing to run in production.")
        return

    amount_kobo = int(amount_naira * 100)

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.email == email.lower()))
        user = result.scalar_one_or_none()
        if user is None:
            print(f"No user found with email: {email}")
            return

        provider_reference = f"DEV-{uuid.uuid4().hex[:12].upper()}"
        print(f"Simulating salary credit of ₦{amount_naira:,.2f} ({amount_kobo} kobo)")
        print(f"Provider reference: {provider_reference}")

        execution = await handle_salary_webhook(
            db=db,
            provider_reference=provider_reference,
            amount_kobo=amount_kobo,
            user_id=user.id,
            settled_at=datetime.now(UTC).isoformat(),
            narration="Salary - Dev simulation",
        )
        await db.commit()

        print(f"\nSplit execution complete:")
        print(f"  Execution ID : {execution.id}")
        print(f"  Status       : {execution.status.value}")
        print(f"  Salary       : ₦{execution.salary_amount_kobo / 100:,.2f}")
        print(f"  Allocated    : ₦{execution.total_allocated_kobo / 100:,.2f}")
        print(f"  Transferred  : ₦{execution.total_transferred_kobo / 100:,.2f}")
        print(f"  Remaining    : ₦{execution.remaining_kobo / 100:,.2f}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python dev_simulate_salary.py <email> <amount_naira>")
        sys.exit(1)
    asyncio.run(simulate(sys.argv[1], float(sys.argv[2])))
