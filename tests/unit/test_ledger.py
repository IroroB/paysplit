"""
Unit tests for the double-entry ledger service.
Tests run against SQLite in-memory via the shared db fixture.
"""
import pytest
import pytest_asyncio

from app.core.enums import LedgerEntryType, TransactionStatus, TransactionType
from app.modules.ledger.service import (
    get_account_balance_kobo,
    get_salary_account_balance_kobo,
    record_salary_credit,
    record_wallet_allocation,
    record_wallet_to_salary,
    record_reversal,
    update_transaction_status,
)
from app.modules.transactions.models import LedgerEntry, Transaction
from sqlalchemy import select
from tests.conftest import make_eligible_user


@pytest.mark.asyncio
async def test_salary_credit_creates_two_ledger_entries(db):
    user = await make_eligible_user(db)
    txn = await record_salary_credit(
        db, user.id, 600_000_00, provider_reference="prov-ref-1"
    )
    await db.flush()

    entries_result = await db.execute(
        select(LedgerEntry).where(LedgerEntry.transaction_id == txn.id)
    )
    entries = entries_result.scalars().all()

    assert len(entries) == 2
    types = {e.entry_type for e in entries}
    assert types == {LedgerEntryType.DEBIT.value, LedgerEntryType.CREDIT.value}


@pytest.mark.asyncio
async def test_salary_credit_balances_sum_to_zero(db):
    """Debit amount must equal credit amount — entries balance."""
    user = await make_eligible_user(db)
    txn = await record_salary_credit(db, user.id, 600_000_00, "prov-ref-2")
    await db.flush()

    entries_result = await db.execute(
        select(LedgerEntry).where(LedgerEntry.transaction_id == txn.id)
    )
    entries = entries_result.scalars().all()
    debits = sum(e.amount_kobo for e in entries if e.entry_type == LedgerEntryType.DEBIT.value)
    credits = sum(e.amount_kobo for e in entries if e.entry_type == LedgerEntryType.CREDIT.value)
    assert debits == credits


@pytest.mark.asyncio
async def test_salary_account_balance_derived_from_ledger(db):
    user = await make_eligible_user(db)
    amount = 600_000_00

    await record_salary_credit(db, user.id, amount, "prov-ref-3")
    await db.flush()

    balance = await get_salary_account_balance_kobo(db, user.id)
    assert balance == amount


@pytest.mark.asyncio
async def test_wallet_allocation_reduces_salary_balance(db):
    from app.modules.wallets.models import Wallet
    from app.core.enums import WalletCategory

    user = await make_eligible_user(db)

    wallet = Wallet(
        user_id=user.id, name="Savings", category=WalletCategory.SAVINGS,
        cached_balance_kobo=0,
    )
    db.add(wallet)
    await db.flush()

    salary_amount = 600_000_00
    allocation = 100_000_00

    await record_salary_credit(db, user.id, salary_amount, "prov-ref-4")
    await record_wallet_allocation(db, user.id, wallet.id, allocation)
    await db.flush()

    salary_balance = await get_salary_account_balance_kobo(db, user.id)
    wallet_balance = await get_account_balance_kobo(db, f"wallet:{wallet.id}")

    assert salary_balance == salary_amount - allocation
    assert wallet_balance == allocation


@pytest.mark.asyncio
async def test_wallet_to_salary_increases_salary_balance(db):
    from app.modules.wallets.models import Wallet
    from app.core.enums import WalletCategory

    user = await make_eligible_user(db)

    wallet = Wallet(
        user_id=user.id, name="Savings", category=WalletCategory.SAVINGS,
        cached_balance_kobo=100_000_00,
    )
    db.add(wallet)
    await db.flush()

    # Seed wallet balance via ledger
    await record_salary_credit(db, user.id, 600_000_00, "prov-ref-5")
    await record_wallet_allocation(db, user.id, wallet.id, 100_000_00)
    await db.flush()

    salary_before = await get_salary_account_balance_kobo(db, user.id)
    await record_wallet_to_salary(db, user.id, wallet.id, 50_000_00)
    await db.flush()

    salary_after = await get_salary_account_balance_kobo(db, user.id)
    wallet_balance = await get_account_balance_kobo(db, f"wallet:{wallet.id}")

    assert salary_after == salary_before + 50_000_00
    assert wallet_balance == 50_000_00


@pytest.mark.asyncio
async def test_reversal_creates_new_offsetting_entries(db):
    user = await make_eligible_user(db)
    txn = await record_salary_credit(db, user.id, 600_000_00, "prov-ref-6")
    await db.flush()

    reversal = await record_reversal(db, txn.id, reason="Test reversal")
    await db.flush()

    # After reversal, net salary balance should be 0
    balance = await get_salary_account_balance_kobo(db, user.id)
    assert balance == 0

    # Reversal is a new transaction — original is untouched
    orig_result = await db.execute(select(Transaction).where(Transaction.id == txn.id))
    original = orig_result.scalar_one()
    assert original.status == TransactionStatus.SUCCESSFUL
    assert reversal.transaction_type == TransactionType.REVERSAL


@pytest.mark.asyncio
async def test_update_transaction_status(db):
    user = await make_eligible_user(db)
    txn = await record_salary_credit(db, user.id, 100_000_00, "prov-ref-7")
    await db.flush()

    assert txn.status == TransactionStatus.SUCCESSFUL

    # Simulate a failed transfer status update
    txn.status = TransactionStatus.PENDING
    updated = await update_transaction_status(
        db, txn.id, TransactionStatus.FAILED, failure_reason="Insufficient balance at provider"
    )
    await db.flush()
    assert updated.status == TransactionStatus.FAILED
    assert updated.failure_reason == "Insufficient balance at provider"


@pytest.mark.asyncio
async def test_zero_balance_for_new_account(db):
    balance = await get_account_balance_kobo(db, "salary:nonexistent-user")
    assert balance == 0
