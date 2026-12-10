"""Check split rules in the database."""
import asyncio
from sqlalchemy import select
from app.database import AsyncSessionLocal
from app.modules.split_rules.models import SplitRule
from app.modules.users.models import User


async def check():
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(SplitRule, User.email)
            .join(User, User.id == SplitRule.user_id)
        )
        rows = result.all()
        if not rows:
            print("No split rules found in the database.")
            return
        for rule, email in rows:
            print(f"Rule: {rule.name}")
            print(f"  User   : {email}")
            print(f"  Status : {rule.status.value}")
            print(f"  Method : {rule.allocation_method.value}")
            print(f"  Value  : {rule.allocation_value}")
            print(f"  Priority: {rule.priority}")
            print()

asyncio.run(check())
