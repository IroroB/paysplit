"""
Double-entry ledger service.

Rules enforced here:
  - Every financial movement creates exactly one Transaction + two LedgerEntry rows.
  - One entry is a DEBIT, one is a CREDIT. They always balance.
  - Entries are immutable. Reversals create new offsetting entries.
  - Balances are DERIVED by summing ledger entries — never stored as mutable columns.
  - All amounts are in integer kobo (minor units). No floats.

account_id conventions:
  Salary account  → "salary:{user_id}"
  Wallet          → "wallet:{wallet_id}"
  External        → "external:{beneficiary_id}"
  Provider/income → "external:provider"
  Fee pool        → "fee:system"
"""
import uuid
from datetime import UTC, datetime

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    Currency,
    LedgerEntryType,
    TransactionStatus,
    TransactionType,
)
from app.modules.transactions.models import LedgerEntry, Transaction

logger = structlog.get_logger(__name__)


def _generate_reference(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12].upper()}"


async def _create_ledger_pair(
    db: AsyncSession,
    transaction_id: str,
    debit_account_id: str,
    credit_account_id: str,
    amount_kobo: int,
    currency: str,
    debit_account_type: str,
    credit_account_type: str,
) -> None:
    """Create one DEBIT and one CREDIT entry for a transaction."""
    db.add(LedgerEntry(
        transaction_id=transaction_id,
        account_id=debit_account_id,
        account_type=debit_account_type,
        entry_type=LedgerEntryType.DEBIT.value,
        amount_kobo=amount_kobo,
        currency=currency,
    ))
    db.add(LedgerEntry(
        transaction_id=transaction_id,
        account_id=credit_account_id,
        account_type=credit_account_type,
        entry_type=LedgerEntryType.CREDIT.value,
        amount_kobo=amount_kobo,
        currency=currency,
    ))


async def record_salary_credit(
    db: AsyncSession,
    user_id: str,
    amount_kobo: int,
    provider_reference: str,
    reference: str | None = None,
    narration: str | None = None,
) -> Transaction:
    """
    Record an incoming salary payment.
    Debit: external provider account
    Credit: user salary account
    """
    ref = reference or _generate_reference("SAL")
    txn = Transaction(
        user_id=user_id,
        reference=ref,
        transaction_type=TransactionType.SALARY_CREDIT,
        amount_kobo=amount_kobo,
        currency=Currency.NGN,
        description="Salary credit",
        narration=narration,
        source_id="provider",
        source_type="external",
        destination_id=user_id,
        destination_type="salary",
        status=TransactionStatus.SUCCESSFUL,
        provider_reference=provider_reference,
        settled_at=datetime.now(UTC),
    )
    db.add(txn)
    await db.flush()

    await _create_ledger_pair(
        db=db,
        transaction_id=txn.id,
        debit_account_id="external:provider",
        credit_account_id=f"salary:{user_id}",
        amount_kobo=amount_kobo,
        currency="NGN",
        debit_account_type="external",
        credit_account_type="salary",
    )

    logger.info("Salary credit recorded", user_id=user_id, amount_kobo=amount_kobo, ref=ref)
    return txn


async def record_wallet_allocation(
    db: AsyncSession,
    user_id: str,
    wallet_id: str,
    amount_kobo: int,
    split_rule_id: str | None = None,
    reference: str | None = None,
) -> Transaction:
    """
    Record a salary-to-wallet allocation.
    Debit: salary account
    Credit: wallet account
    """
    ref = reference or _generate_reference("WAL")
    txn = Transaction(
        user_id=user_id,
        reference=ref,
        transaction_type=TransactionType.WALLET_ALLOCATION,
        amount_kobo=amount_kobo,
        currency=Currency.NGN,
        description="Wallet allocation",
        source_id=user_id,
        source_type="salary",
        destination_id=wallet_id,
        destination_type="wallet",
        status=TransactionStatus.SUCCESSFUL,
        settled_at=datetime.now(UTC),
    )
    db.add(txn)
    await db.flush()

    await _create_ledger_pair(
        db=db,
        transaction_id=txn.id,
        debit_account_id=f"salary:{user_id}",
        credit_account_id=f"wallet:{wallet_id}",
        amount_kobo=amount_kobo,
        currency="NGN",
        debit_account_type="salary",
        credit_account_type="wallet",
    )

    # Update the wallet balance cache
    from app.modules.wallets.models import Wallet
    result = await db.execute(select(Wallet).where(Wallet.id == wallet_id))
    wallet = result.scalar_one_or_none()
    if wallet:
        wallet.cached_balance_kobo += amount_kobo

    logger.info(
        "Wallet allocation recorded",
        user_id=user_id,
        wallet_id=wallet_id,
        amount_kobo=amount_kobo,
    )
    return txn


async def record_beneficiary_transfer(
    db: AsyncSession,
    user_id: str,
    beneficiary_id: str,
    amount_kobo: int,
    idempotency_key: str,
    provider_reference: str | None = None,
    narration: str | None = None,
) -> Transaction:
    """
    Record an outbound beneficiary transfer.
    Debit: salary account
    Credit: external beneficiary account
    Status starts as PENDING — updated via webhook.
    """
    ref = _generate_reference("TRF")
    txn = Transaction(
        user_id=user_id,
        reference=ref,
        transaction_type=TransactionType.BENEFICIARY_TRANSFER,
        amount_kobo=amount_kobo,
        currency=Currency.NGN,
        description="Beneficiary transfer",
        narration=narration,
        source_id=user_id,
        source_type="salary",
        destination_id=beneficiary_id,
        destination_type="beneficiary",
        status=TransactionStatus.PENDING,
        provider_reference=provider_reference,
        idempotency_key=idempotency_key,
    )
    db.add(txn)
    await db.flush()

    await _create_ledger_pair(
        db=db,
        transaction_id=txn.id,
        debit_account_id=f"salary:{user_id}",
        credit_account_id=f"external:{beneficiary_id}",
        amount_kobo=amount_kobo,
        currency="NGN",
        debit_account_type="salary",
        credit_account_type="external",
    )

    logger.info(
        "Beneficiary transfer recorded",
        user_id=user_id,
        beneficiary_id=beneficiary_id,
        amount_kobo=amount_kobo,
    )
    return txn


async def record_wallet_to_salary(
    db: AsyncSession,
    user_id: str,
    wallet_id: str,
    amount_kobo: int,
    reference: str | None = None,
) -> Transaction:
    """
    Record a movement from a wallet back to the salary account.
    Debit: wallet account
    Credit: salary account
    """
    ref = reference or _generate_reference("WTS")
    txn = Transaction(
        user_id=user_id,
        reference=ref,
        transaction_type=TransactionType.WALLET_TO_SALARY,
        amount_kobo=amount_kobo,
        currency=Currency.NGN,
        description="Wallet to salary account",
        source_id=wallet_id,
        source_type="wallet",
        destination_id=user_id,
        destination_type="salary",
        status=TransactionStatus.SUCCESSFUL,
        settled_at=datetime.now(UTC),
    )
    db.add(txn)
    await db.flush()

    await _create_ledger_pair(
        db=db,
        transaction_id=txn.id,
        debit_account_id=f"wallet:{wallet_id}",
        credit_account_id=f"salary:{user_id}",
        amount_kobo=amount_kobo,
        currency="NGN",
        debit_account_type="wallet",
        credit_account_type="salary",
    )

    # Update wallet balance cache
    from app.modules.wallets.models import Wallet
    result = await db.execute(select(Wallet).where(Wallet.id == wallet_id))
    wallet = result.scalar_one_or_none()
    if wallet:
        wallet.cached_balance_kobo -= amount_kobo

    logger.info(
        "Wallet-to-salary movement recorded",
        user_id=user_id,
        wallet_id=wallet_id,
        amount_kobo=amount_kobo,
    )
    return txn


async def get_account_balance_kobo(db: AsyncSession, account_id: str) -> int:
    """
    Derive the balance for an account from ledger entries.
    Balance = SUM(credits) - SUM(debits) for the account_id.
    This is the authoritative balance — not the cached column.
    """
    credits_result = await db.execute(
        select(func.coalesce(func.sum(LedgerEntry.amount_kobo), 0)).where(
            LedgerEntry.account_id == account_id,
            LedgerEntry.entry_type == LedgerEntryType.CREDIT.value,
        )
    )
    total_credits = credits_result.scalar_one() or 0

    debits_result = await db.execute(
        select(func.coalesce(func.sum(LedgerEntry.amount_kobo), 0)).where(
            LedgerEntry.account_id == account_id,
            LedgerEntry.entry_type == LedgerEntryType.DEBIT.value,
        )
    )
    total_debits = debits_result.scalar_one() or 0

    return int(total_credits) - int(total_debits)


async def get_salary_account_balance_kobo(db: AsyncSession, user_id: str) -> int:
    return await get_account_balance_kobo(db, f"salary:{user_id}")


async def update_transaction_status(
    db: AsyncSession,
    transaction_id: str,
    new_status: TransactionStatus,
    failure_reason: str | None = None,
    provider_reference: str | None = None,
) -> Transaction:
    result = await db.execute(
        select(Transaction).where(Transaction.id == transaction_id)
    )
    txn = result.scalar_one_or_none()
    if txn is None:
        logger.warning("update_transaction_status: transaction not found", id=transaction_id)
        return txn  # type: ignore

    txn.status = new_status
    if failure_reason:
        txn.failure_reason = failure_reason
    if provider_reference:
        txn.provider_reference = provider_reference
    if new_status == TransactionStatus.SUCCESSFUL:
        txn.settled_at = datetime.now(UTC)

    return txn


async def record_reversal(
    db: AsyncSession,
    original_transaction_id: str,
    reason: str,
) -> Transaction:
    """
    Reverse a transaction by creating new offsetting ledger entries.
    The original entries and transaction are never modified.
    """
    orig_result = await db.execute(
        select(Transaction).where(Transaction.id == original_transaction_id)
    )
    original = orig_result.scalar_one_or_none()
    if original is None:
        raise ValueError(f"Transaction {original_transaction_id} not found for reversal.")

    ref = _generate_reference("REV")
    reversal = Transaction(
        user_id=original.user_id,
        reference=ref,
        transaction_type=TransactionType.REVERSAL,
        amount_kobo=original.amount_kobo,
        currency=original.currency,
        description=f"Reversal of {original.reference}: {reason}",
        source_id=original.destination_id,
        source_type=original.destination_type,
        destination_id=original.source_id,
        destination_type=original.source_type,
        status=TransactionStatus.SUCCESSFUL,
        settled_at=datetime.now(UTC),
    )
    db.add(reversal)
    await db.flush()

    # Swap debit and credit of the original entries
    orig_entries = await db.execute(
        select(LedgerEntry).where(LedgerEntry.transaction_id == original_transaction_id)
    )
    for entry in orig_entries.scalars().all():
        reversed_type = (
            LedgerEntryType.CREDIT.value
            if entry.entry_type == LedgerEntryType.DEBIT.value
            else LedgerEntryType.DEBIT.value
        )
        db.add(LedgerEntry(
            transaction_id=reversal.id,
            account_id=entry.account_id,
            account_type=entry.account_type,
            entry_type=reversed_type,
            amount_kobo=entry.amount_kobo,
            currency=entry.currency,
        ))

    logger.info(
        "Reversal recorded",
        original_ref=original.reference,
        reversal_ref=ref,
        reason=reason,
    )
    return reversal
