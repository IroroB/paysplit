import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import SplitRuleStatus, TransactionStatus
from app.core.exceptions import (
    InsufficientFundsError,
    NotFoundError,
    WalletNonZeroBalanceError,
    WalletPendingTransactionsError,
)
from app.modules.transactions.models import Transaction
from app.modules.wallets.models import Wallet
from app.modules.wallets.schemas import WalletCreateRequest, WalletUpdateRequest

logger = structlog.get_logger(__name__)


async def create_wallet(
    db: AsyncSession,
    user_id: str,
    data: WalletCreateRequest,
) -> Wallet:
    wallet = Wallet(
        user_id=user_id,
        name=data.name,
        category=data.category,
        description=data.description,
        target_amount_kobo=data.target_amount_kobo,
        cached_balance_kobo=0,
    )
    db.add(wallet)
    await db.flush()
    logger.info("Wallet created", user_id=user_id, wallet_id=wallet.id)
    return wallet


async def list_wallets(db: AsyncSession, user_id: str) -> list[Wallet]:
    result = await db.execute(
        select(Wallet)
        .where(Wallet.user_id == user_id, Wallet.is_active.is_(True))
        .order_by(Wallet.created_at.asc())
    )
    return list(result.scalars().all())


async def get_wallet(db: AsyncSession, user_id: str, wallet_id: str) -> Wallet:
    result = await db.execute(
        select(Wallet).where(Wallet.id == wallet_id, Wallet.user_id == user_id)
    )
    wallet = result.scalar_one_or_none()
    if wallet is None:
        raise NotFoundError("Wallet")
    return wallet


async def update_wallet(
    db: AsyncSession,
    user_id: str,
    wallet_id: str,
    data: WalletUpdateRequest,
) -> Wallet:
    wallet = await get_wallet(db, user_id, wallet_id)
    if data.name is not None:
        wallet.name = data.name.strip()
    if data.category is not None:
        wallet.category = data.category
    if data.description is not None:
        wallet.description = data.description
    if data.clear_target:
        wallet.target_amount_kobo = None
    elif data.target_amount_kobo is not None:
        wallet.target_amount_kobo = data.target_amount_kobo
    return wallet


async def delete_wallet(db: AsyncSession, user_id: str, wallet_id: str) -> None:
    wallet = await get_wallet(db, user_id, wallet_id)

    if wallet.cached_balance_kobo != 0:
        raise WalletNonZeroBalanceError()

    # Check for pending transactions targeting this wallet
    result = await db.execute(
        select(Transaction).where(
            Transaction.destination_id == wallet_id,
            Transaction.status == TransactionStatus.PENDING,
        )
    )
    if result.scalar_one_or_none():
        raise WalletPendingTransactionsError()

    # Pause any linked split rule rather than deleting (preserve history)
    from app.modules.split_rules.models import SplitRule
    from app.core.enums import DestinationType
    rule_result = await db.execute(
        select(SplitRule).where(
            SplitRule.destination_id == wallet_id,
            SplitRule.destination_type == DestinationType.WALLET,
            SplitRule.user_id == user_id,
        )
    )
    rule = rule_result.scalar_one_or_none()
    if rule and rule.status == SplitRuleStatus.ACTIVE:
        rule.status = SplitRuleStatus.PAUSED

    # Soft delete
    wallet.is_active = False
    logger.info("Wallet deleted", user_id=user_id, wallet_id=wallet_id)


async def move_to_salary(
    db: AsyncSession,
    user_id: str,
    wallet_id: str,
    amount_kobo: int,
) -> Transaction:
    from app.modules.ledger.service import record_wallet_to_salary

    wallet = await get_wallet(db, user_id, wallet_id)

    if wallet.cached_balance_kobo < amount_kobo:
        raise InsufficientFundsError()

    # Check for pending transactions on the wallet before moving
    result = await db.execute(
        select(Transaction).where(
            Transaction.destination_id == wallet_id,
            Transaction.status == TransactionStatus.PENDING,
        )
    )
    if result.scalar_one_or_none():
        raise WalletPendingTransactionsError()

    txn = await record_wallet_to_salary(db, user_id, wallet_id, amount_kobo)
    logger.info(
        "Wallet-to-salary movement recorded",
        user_id=user_id,
        wallet_id=wallet_id,
        amount_kobo=amount_kobo,
    )
    return txn


async def get_wallet_summary(db: AsyncSession, user_id: str, wallet_id: str) -> dict:
    from app.modules.ledger.service import get_account_balance_kobo
    from app.core.enums import TransactionType

    wallet = await get_wallet(db, user_id, wallet_id)

    # Total allocated = sum of WALLET_ALLOCATION transactions to this wallet
    alloc_result = await db.execute(
        select(Transaction).where(
            Transaction.destination_id == wallet_id,
            Transaction.transaction_type == TransactionType.WALLET_ALLOCATION,
            Transaction.status == TransactionStatus.SUCCESSFUL,
        )
    )
    total_allocated = sum(t.amount_kobo for t in alloc_result.scalars().all())

    # Total moved back to salary
    moved_result = await db.execute(
        select(Transaction).where(
            Transaction.source_id == wallet_id,
            Transaction.transaction_type == TransactionType.WALLET_TO_SALARY,
            Transaction.status == TransactionStatus.SUCCESSFUL,
        )
    )
    total_moved = sum(t.amount_kobo for t in moved_result.scalars().all())

    # Authoritative balance from ledger
    balance = await get_account_balance_kobo(db, f"wallet:{wallet_id}")

    return {
        "balance_kobo": balance,
        "total_allocated_kobo": total_allocated,
        "total_moved_to_salary_kobo": total_moved,
    }
