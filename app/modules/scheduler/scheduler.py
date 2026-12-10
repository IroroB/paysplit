"""
APScheduler setup.

The salary split itself is event-driven (triggered by the Paystack webhook).
The scheduler provides two supporting jobs:

1. daily_salary_check   — Runs at 09:00 WAT every day. Finds users whose
                          expected salary day has passed but no salary has
                          arrived. Marks status so the dashboard can show
                          "Salary awaited" rather than nothing.

2. monthly_summary_job  — Runs at 08:00 WAT on the 1st of every month.
                          Sends the previous month's split summary email
                          to users who had at least one split executed.
"""
import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.jobstores.memory import MemoryJobStore

from app.config import get_settings

logger = structlog.get_logger(__name__)
settings = get_settings()

_scheduler: AsyncIOScheduler | None = None


def get_scheduler() -> AsyncIOScheduler:
    global _scheduler
    if _scheduler is None:
        jobstores = {"default": MemoryJobStore()}
        _scheduler = AsyncIOScheduler(
            jobstores=jobstores,
            timezone=settings.scheduler_timezone,
        )
    return _scheduler


async def daily_salary_check() -> None:
    """
    Check for users whose expected salary day has arrived but no salary has
    been received. This is purely informational — it does NOT trigger a split.
    """
    from datetime import date
    from sqlalchemy import select
    from app.database import AsyncSessionLocal
    from app.modules.users.models import User, VirtualAccount
    from app.core.enums import KYCStatus, VirtualAccountStatus

    today = date.today()
    logger.info("Running daily salary check", date=str(today))

    async with AsyncSessionLocal() as db:
        try:
            result = await db.execute(
                select(User).where(
                    User.kyc_status == KYCStatus.APPROVED,
                    User.expected_salary_day == today.day,
                )
            )
            users = result.scalars().all()

            for user in users:
                # Check if salary has arrived this month
                from app.modules.transactions.models import Transaction
                from app.core.enums import TransactionType, TransactionStatus
                from datetime import datetime, timezone

                start_of_month = datetime(today.year, today.month, 1, tzinfo=timezone.utc)
                salary_result = await db.execute(
                    select(Transaction).where(
                        Transaction.user_id == user.id,
                        Transaction.transaction_type == TransactionType.SALARY_CREDIT,
                        Transaction.status == TransactionStatus.SUCCESSFUL,
                        Transaction.created_at >= start_of_month,
                    )
                )
                if salary_result.scalar_one_or_none() is None:
                    logger.info(
                        "Salary awaited for user",
                        user_id=user.id,
                        expected_day=user.expected_salary_day,
                    )
        except Exception as exc:
            logger.error("Daily salary check error", error=str(exc))
            await db.rollback()


async def monthly_summary_job() -> None:
    """
    Send monthly split summary emails to users who had a split this month.
    """
    from datetime import date, datetime, timezone
    from calendar import monthrange
    from sqlalchemy import select, func
    from app.database import AsyncSessionLocal
    from app.modules.users.models import User
    from app.modules.split_engine.models import SplitExecution
    from app.modules.transactions.models import Transaction
    from app.core.enums import TransactionType, TransactionStatus
    from app.modules.notifications.service import send_monthly_summary_email

    today = date.today()
    # Previous month
    if today.month == 1:
        year, month = today.year - 1, 12
    else:
        year, month = today.year, today.month - 1

    last_day = monthrange(year, month)[1]
    start = datetime(year, month, 1, tzinfo=timezone.utc)
    end = datetime(year, month, last_day, 23, 59, 59, tzinfo=timezone.utc)
    month_label = start.strftime("%B %Y")

    logger.info("Running monthly summary job", month=month_label)

    async with AsyncSessionLocal() as db:
        try:
            # Find users who had at least one split execution last month
            result = await db.execute(
                select(SplitExecution.user_id)
                .where(
                    SplitExecution.created_at >= start,
                    SplitExecution.created_at <= end,
                )
                .distinct()
            )
            user_ids = [row[0] for row in result.all()]

            for user_id in user_ids:
                user_result = await db.execute(
                    select(User).where(User.id == user_id)
                )
                user = user_result.scalar_one_or_none()
                if not user:
                    continue

                # Aggregate totals for the period
                salary_result = await db.execute(
                    select(func.coalesce(func.sum(Transaction.amount_kobo), 0)).where(
                        Transaction.user_id == user_id,
                        Transaction.transaction_type == TransactionType.SALARY_CREDIT,
                        Transaction.status == TransactionStatus.SUCCESSFUL,
                        Transaction.created_at >= start,
                        Transaction.created_at <= end,
                    )
                )
                total_received = salary_result.scalar_one() or 0

                from app.core.enums import TransactionType as TT
                alloc_result = await db.execute(
                    select(func.coalesce(func.sum(Transaction.amount_kobo), 0)).where(
                        Transaction.user_id == user_id,
                        Transaction.transaction_type == TT.WALLET_ALLOCATION,
                        Transaction.status == TransactionStatus.SUCCESSFUL,
                        Transaction.created_at >= start,
                        Transaction.created_at <= end,
                    )
                )
                total_allocated = alloc_result.scalar_one() or 0

                transfer_result = await db.execute(
                    select(func.coalesce(func.sum(Transaction.amount_kobo), 0)).where(
                        Transaction.user_id == user_id,
                        Transaction.transaction_type == TT.BENEFICIARY_TRANSFER,
                        Transaction.status == TransactionStatus.SUCCESSFUL,
                        Transaction.created_at >= start,
                        Transaction.created_at <= end,
                    )
                )
                total_transferred = transfer_result.scalar_one() or 0

                try:
                    await send_monthly_summary_email(user.email, user.first_name, {
                        "month": month_label,
                        "total_received_kobo": total_received,
                        "total_allocated_kobo": total_allocated,
                        "total_transferred_kobo": total_transferred,
                    })
                except Exception as exc:
                    logger.warning("Monthly summary email failed", user_id=user_id, error=str(exc))

        except Exception as exc:
            logger.error("Monthly summary job error", error=str(exc))
            await db.rollback()


def start_scheduler() -> None:
    scheduler = get_scheduler()

    scheduler.add_job(
        daily_salary_check,
        trigger="cron",
        hour=9,
        minute=0,
        id="daily_salary_check",
        replace_existing=True,
    )

    scheduler.add_job(
        monthly_summary_job,
        trigger="cron",
        day=1,
        hour=8,
        minute=0,
        id="monthly_summary_job",
        replace_existing=True,
    )

    scheduler.start()
    logger.info("Scheduler started", timezone=settings.scheduler_timezone)


def stop_scheduler() -> None:
    scheduler = get_scheduler()
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")
