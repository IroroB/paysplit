"""
Dashboard summary service (FR-21).
Provides a single aggregate the frontend can render in one call:
  - Salary account details and current balance
  - Salary received this month
  - Total successfully allocated
  - Total wallet balance
  - Salary remaining in the collection account
  - Next expected salary / split date
  - Wallets with balances
  - Recent transactions with statuses
  - Onboarding prompts (verification / account status)
"""
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import KYCStatus, TransactionStatus, TransactionType
from app.modules.transactions.models import Transaction
from app.modules.users.models import User, VirtualAccount
from app.modules.users.service import get_next_expected_salary_date
from app.modules.wallets.models import Wallet

logger = structlog.get_logger(__name__)


def _kobo_to_naira_str(amount_kobo: int) -> str:
    return f"₦{amount_kobo / 100:,.2f}"


async def get_dashboard(db: AsyncSession, user: User) -> dict:
    now = datetime.now(UTC)
    start_of_month = datetime(now.year, now.month, 1, tzinfo=UTC)
    thirty_days_ago = now - timedelta(days=30)

    # ── Salary account ─────────────────────────────────────
    va_result = await db.execute(
        select(VirtualAccount).where(VirtualAccount.user_id == user.id)
    )
    va = va_result.scalar_one_or_none()

    from app.modules.ledger.service import get_salary_account_balance_kobo
    salary_balance_kobo = (
        await get_salary_account_balance_kobo(db, user.id) if va else 0
    )

    # ── Salary received this month ──────────────────────────
    received_result = await db.execute(
        select(func.coalesce(func.sum(Transaction.amount_kobo), 0)).where(
            Transaction.user_id == user.id,
            Transaction.transaction_type == TransactionType.SALARY_CREDIT,
            Transaction.status == TransactionStatus.SUCCESSFUL,
            Transaction.created_at >= start_of_month,
        )
    )
    salary_received_this_month = received_result.scalar_one() or 0

    # ── Totals over the last 30 days ────────────────────────
    allocated_result = await db.execute(
        select(func.coalesce(func.sum(Transaction.amount_kobo), 0)).where(
            Transaction.user_id == user.id,
            Transaction.transaction_type == TransactionType.WALLET_ALLOCATION,
            Transaction.status == TransactionStatus.SUCCESSFUL,
            Transaction.created_at >= thirty_days_ago,
        )
    )
    total_allocated = allocated_result.scalar_one() or 0

    transferred_result = await db.execute(
        select(func.coalesce(func.sum(Transaction.amount_kobo), 0)).where(
            Transaction.user_id == user.id,
            Transaction.transaction_type == TransactionType.BENEFICIARY_TRANSFER,
            Transaction.status == TransactionStatus.SUCCESSFUL,
            Transaction.created_at >= thirty_days_ago,
        )
    )
    total_transferred = transferred_result.scalar_one() or 0

    # ── Wallets ─────────────────────────────────────────────
    wallets_result = await db.execute(
        select(Wallet).where(
            Wallet.user_id == user.id, Wallet.is_active.is_(True)
        ).order_by(Wallet.created_at.asc())
    )
    wallets = wallets_result.scalars().all()
    total_wallet_balance = sum(w.cached_balance_kobo for w in wallets)

    wallet_list = []
    for w in wallets:
        progress = None
        if w.target_amount_kobo:
            progress = round((w.cached_balance_kobo / w.target_amount_kobo) * 100, 2)
        wallet_list.append({
            "id": w.id,
            "name": w.name,
            "category": w.category.value,
            "balance_kobo": w.cached_balance_kobo,
            "target_amount_kobo": w.target_amount_kobo,
            "target_progress_percent": progress,
        })

    # ── Recent transactions ─────────────────────────────────
    recent_result = await db.execute(
        select(Transaction).where(Transaction.user_id == user.id)
        .order_by(Transaction.created_at.desc()).limit(5)
    )
    recent_txns = recent_result.scalars().all()
    recent = [
        {
            "reference": t.reference,
            "transaction_type": t.transaction_type.value,
            "amount_kobo": t.amount_kobo,
            "status": t.status.value,
            "created_at": t.created_at.isoformat(),
        }
        for t in recent_txns
    ]

    # ── Next expected salary date ───────────────────────────
    next_expected = get_next_expected_salary_date(user)

    # ── Onboarding prompts ──────────────────────────────────
    prompts = []
    if not user.email_verified:
        prompts.append("Verify your email address to continue.")
    if user.kyc_status != KYCStatus.APPROVED:
        prompts.append(
            "Complete identity verification to unlock financial features."
        )
    if va is None:
        prompts.append(
            "Your salary account has not been provisioned yet. It will be "
            "created automatically once verification is approved."
        )
    if not wallets:
        prompts.append("Create your first wallet to start organising your salary.")

    # ── Split readiness ──────────────────────────────────────
    can_run_now = bool(
        user.kyc_status == KYCStatus.APPROVED and va is not None and salary_balance_kobo > 0
    )

    return {
        "user": {
            "first_name": user.first_name,
            "email": user.email,
            "kyc_status": user.kyc_status.value,
            "email_verified": user.email_verified,
        },
        "salary_account": {
            "account_number": va.account_number if va else None,
            "account_name": va.account_name if va else None,
            "bank_name": va.bank_name if va else None,
            "status": va.status.value if va else "not_provisioned",
            "balance_kobo": salary_balance_kobo,
            "balance_display": _kobo_to_naira_str(salary_balance_kobo),
        },
        "summary": {
            "salary_received_this_month_kobo": salary_received_this_month,
            "total_allocated_kobo": total_allocated,
            "total_transferred_kobo": total_transferred,
            "total_wallet_balance_kobo": total_wallet_balance,
            "salary_remaining_kobo": salary_balance_kobo,
            "salary_received_display": _kobo_to_naira_str(salary_received_this_month),
            "total_allocated_display": _kobo_to_naira_str(total_allocated),
            "total_wallet_balance_display": _kobo_to_naira_str(total_wallet_balance),
            "salary_remaining_display": _kobo_to_naira_str(salary_balance_kobo),
        },
        "next_expected_salary_date": next_expected.isoformat() if next_expected else None,
        "next_expected_split_date": next_expected.isoformat() if next_expected else None,
        "wallets": wallet_list,
        "recent_transactions": recent,
        "can_run_split_now": can_run_now,
        "onboarding_prompts": prompts,
    }
