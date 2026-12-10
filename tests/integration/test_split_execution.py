"""Integration tests for the split execution flow."""
import pytest
from sqlalchemy import select

from app.core.enums import (
    AllocationMethod,
    DestinationType,
    SplitExecutionStatus,
    SplitRuleExecutionStatus,
    SplitRuleStatus,
    WalletCategory,
)
from app.modules.ledger.service import (
    get_salary_account_balance_kobo,
    record_salary_credit,
)
from app.modules.split_engine.models import SplitExecution, SplitRuleExecution
from app.modules.split_engine.service import execute_split, run_now
from app.modules.split_rules.models import SplitRule
from app.modules.wallets.models import Wallet
from tests.conftest import make_eligible_user


@pytest.mark.asyncio
async def test_automatic_split_allocates_to_wallet(db):
    user = await make_eligible_user(db)

    wallet = Wallet(
        user_id=user.id, name="Savings",
        category=WalletCategory.SAVINGS, cached_balance_kobo=0,
    )
    db.add(wallet)
    await db.flush()

    rule = SplitRule(
        user_id=user.id, name="10% to Savings",
        destination_type=DestinationType.WALLET,
        destination_id=wallet.id,
        allocation_method=AllocationMethod.PERCENTAGE,
        allocation_value=1000,  # 10%
        priority=1, status=SplitRuleStatus.ACTIVE,
    )
    db.add(rule)
    await db.flush()

    salary = 600_000_00
    txn = await record_salary_credit(db, user.id, salary, "prov-ref-exec-1")
    await db.flush()

    execution = await execute_split(db, user.id, txn.id, salary)
    await db.flush()

    assert execution.status == SplitExecutionStatus.SUCCESSFUL
    assert execution.total_allocated_kobo == 60_000_00
    assert execution.remaining_kobo == 540_000_00

    # Wallet balance cache should be updated
    await db.refresh(wallet)
    assert wallet.cached_balance_kobo == 60_000_00


@pytest.mark.asyncio
async def test_duplicate_execution_raises_error(db):
    from app.core.exceptions import DuplicateExecutionError

    user = await make_eligible_user(db)
    txn = await record_salary_credit(db, user.id, 600_000_00, "prov-ref-dup-1")
    await db.flush()

    await execute_split(db, user.id, txn.id, 600_000_00)
    await db.flush()

    with pytest.raises(DuplicateExecutionError):
        await execute_split(db, user.id, txn.id, 600_000_00)


@pytest.mark.asyncio
async def test_insufficient_funds_skips_rule(db):
    user = await make_eligible_user(db)

    wallet = Wallet(
        user_id=user.id, name="Big Goal",
        category=WalletCategory.SAVINGS, cached_balance_kobo=0,
    )
    db.add(wallet)
    await db.flush()

    # Rule asks for ₦700,000 but salary is ₦600,000
    rule = SplitRule(
        user_id=user.id, name="Big Rule",
        destination_type=DestinationType.WALLET,
        destination_id=wallet.id,
        allocation_method=AllocationMethod.FIXED,
        allocation_value=700_000_00,
        priority=1, status=SplitRuleStatus.ACTIVE,
    )
    db.add(rule)
    await db.flush()

    salary = 600_000_00
    txn = await record_salary_credit(db, user.id, salary, "prov-ref-insuf-1")
    await db.flush()

    execution = await execute_split(db, user.id, txn.id, salary)
    await db.flush()

    assert execution.status == SplitExecutionStatus.FAILED
    assert execution.total_allocated_kobo == 0
    assert execution.remaining_kobo == salary

    rule_execs_result = await db.execute(
        select(SplitRuleExecution).where(
            SplitRuleExecution.split_execution_id == execution.id
        )
    )
    re = rule_execs_result.scalar_one()
    assert re.status == SplitRuleExecutionStatus.SKIPPED_INSUFFICIENT_FUNDS


@pytest.mark.asyncio
async def test_partial_execution_when_some_rules_funded(db):
    user = await make_eligible_user(db)

    wallet1 = Wallet(user_id=user.id, name="W1", category=WalletCategory.SAVINGS, cached_balance_kobo=0)
    wallet2 = Wallet(user_id=user.id, name="W2", category=WalletCategory.EMERGENCY, cached_balance_kobo=0)
    db.add(wallet1)
    db.add(wallet2)
    await db.flush()

    rule1 = SplitRule(
        user_id=user.id, name="R1",
        destination_type=DestinationType.WALLET, destination_id=wallet1.id,
        allocation_method=AllocationMethod.FIXED, allocation_value=100_000_00,
        priority=1, status=SplitRuleStatus.ACTIVE,
    )
    rule2 = SplitRule(
        user_id=user.id, name="R2",
        destination_type=DestinationType.WALLET, destination_id=wallet2.id,
        allocation_method=AllocationMethod.FIXED, allocation_value=600_000_00,  # too big
        priority=2, status=SplitRuleStatus.ACTIVE,
    )
    db.add(rule1)
    db.add(rule2)
    await db.flush()

    salary = 600_000_00
    txn = await record_salary_credit(db, user.id, salary, "prov-ref-partial-1")
    await db.flush()

    execution = await execute_split(db, user.id, txn.id, salary)
    await db.flush()

    assert execution.status == SplitExecutionStatus.PARTIALLY_COMPLETED
    assert execution.total_allocated_kobo == 100_000_00
    assert execution.remaining_kobo == 500_000_00


@pytest.mark.asyncio
async def test_run_now_raises_when_no_eligible_funds(db):
    from app.core.exceptions import NoEligibleFundsError

    user = await make_eligible_user(db)
    # No salary credited — balance is 0
    with pytest.raises(NoEligibleFundsError):
        await run_now(db, user.id)


@pytest.mark.asyncio
async def test_draft_rules_not_executed(db):
    user = await make_eligible_user(db)

    wallet = Wallet(user_id=user.id, name="Draft Target",
                    category=WalletCategory.SAVINGS, cached_balance_kobo=0)
    db.add(wallet)
    await db.flush()

    # DRAFT rule — should not be included
    rule = SplitRule(
        user_id=user.id, name="Draft Rule",
        destination_type=DestinationType.WALLET, destination_id=wallet.id,
        allocation_method=AllocationMethod.FIXED, allocation_value=100_000_00,
        priority=1, status=SplitRuleStatus.DRAFT,
    )
    db.add(rule)
    await db.flush()

    salary = 600_000_00
    txn = await record_salary_credit(db, user.id, salary, "prov-ref-draft-1")
    await db.flush()

    execution = await execute_split(db, user.id, txn.id, salary)
    await db.flush()

    # No active rules — execution should fail (no allocations)
    assert execution.total_allocated_kobo == 0
    assert execution.status == SplitExecutionStatus.FAILED
