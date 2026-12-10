"""
Split execution orchestrator.

Ties together the pure engine, the ledger, the payout provider, and the ORM.
The pure engine (engine.py) never imports anything from here.
"""
import uuid
from datetime import UTC, datetime

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    DestinationType,
    SplitExecutionStatus,
    SplitRuleExecutionStatus,
    SplitRuleStatus,
    TransactionStatus,
)
from app.core.exceptions import DuplicateExecutionError, NoEligibleFundsError, NotFoundError
from app.modules.split_engine.engine import SplitRuleInput, compute_split_plan
from app.modules.split_engine.models import SplitExecution, SplitRuleExecution
from app.modules.split_rules.models import SplitRule
from app.modules.transactions.models import Transaction

logger = structlog.get_logger(__name__)


async def execute_split(
    db: AsyncSession,
    user_id: str,
    salary_transaction_id: str,
    salary_amount_kobo: int,
    trigger: str = "automatic",
) -> SplitExecution:
    """
    Execute the split for a confirmed salary payment.

    The unique constraint on SplitExecution.salary_transaction_id provides
    database-level duplicate prevention. This check here gives a clean error
    before the DB constraint fires.
    """
    from app.modules.ledger.service import get_salary_account_balance_kobo

    # Guard: check for existing execution for this salary transaction
    existing = await db.execute(
        select(SplitExecution).where(
            SplitExecution.salary_transaction_id == salary_transaction_id
        )
    )
    if existing.scalar_one_or_none():
        raise DuplicateExecutionError()

    # Load active rules ordered by priority, then created_at (tie-breaker)
    rules_result = await db.execute(
        select(SplitRule).where(
            SplitRule.user_id == user_id,
            SplitRule.status == SplitRuleStatus.ACTIVE,
        ).order_by(SplitRule.priority.asc(), SplitRule.created_at.asc())
    )
    rules = list(rules_result.scalars().all())

    # Resolve destination names and build engine inputs
    rule_inputs: list[SplitRuleInput] = []
    for rule in rules:
        dest_name = await _resolve_destination_name(db, rule.destination_type, rule.destination_id)
        rule_inputs.append(SplitRuleInput(
            id=rule.id,
            name=rule.name,
            destination_type=rule.destination_type,
            destination_id=rule.destination_id,
            destination_name=dest_name,
            allocation_method=rule.allocation_method,
            allocation_value=rule.allocation_value,
            priority=rule.priority,
            created_at=rule.created_at,
        ))

    # Available funds = current ledger balance.
    # If this is called right after a salary credit within the same session,
    # fall back to salary_amount_kobo to ensure the credit is visible.
    available_kobo = await get_salary_account_balance_kobo(db, user_id)
    if available_kobo <= 0:
        available_kobo = salary_amount_kobo

    # Run the pure engine — no I/O inside
    plan = compute_split_plan(
        salary_amount_kobo=salary_amount_kobo,
        available_kobo=available_kobo,
        rules=rule_inputs,
    )

    # Persist the execution record
    execution = SplitExecution(
        user_id=user_id,
        salary_transaction_id=salary_transaction_id,
        trigger=trigger,
        salary_amount_kobo=salary_amount_kobo,
        total_allocated_kobo=0,
        total_transferred_kobo=0,
        remaining_kobo=available_kobo,
        status=SplitExecutionStatus.PENDING,
    )
    db.add(execution)
    await db.flush()

    total_wallet = 0
    total_transfer = 0

    # Process each allocation in the plan
    for allocation in plan.allocations:
        txn_id = None

        if allocation.status == SplitRuleExecutionStatus.SUCCESSFUL:
            if allocation.destination_type == DestinationType.WALLET:
                txn = await _process_wallet_allocation(
                    db, user_id, allocation.destination_id,
                    allocation.actual_amount_kobo, rule_id=allocation.rule_id,
                )
                txn_id = txn.id
                total_wallet += allocation.actual_amount_kobo

            elif allocation.destination_type == DestinationType.BENEFICIARY:
                txn = await _process_beneficiary_transfer(
                    db, user_id, allocation.destination_id,
                    allocation.actual_amount_kobo,
                    allocation.destination_name,
                    execution_id=execution.id,
                )
                txn_id = txn.id
                total_transfer += allocation.actual_amount_kobo

        # Record per-rule result
        rule_exec = SplitRuleExecution(
            split_execution_id=execution.id,
            split_rule_id=allocation.rule_id,
            transaction_id=txn_id,
            rule_name=allocation.rule_name,
            destination_type=allocation.destination_type.value,
            destination_id=allocation.destination_id,
            destination_name=allocation.destination_name,
            priority=allocation.priority,
            allocation_method=allocation.allocation_method.value,
            allocation_value=allocation.allocation_value,
            requested_amount_kobo=allocation.requested_amount_kobo,
            actual_amount_kobo=allocation.actual_amount_kobo,
            available_at_execution_kobo=allocation.available_at_execution_kobo,
            status=allocation.status,
            failure_reason=allocation.failure_reason,
        )
        db.add(rule_exec)

    # Update execution totals
    execution.total_allocated_kobo = total_wallet
    execution.total_transferred_kobo = total_transfer
    execution.remaining_kobo = plan.remaining_kobo
    execution.status = plan.overall_status
    execution.executed_at = datetime.now(UTC)

    await db.flush()

    logger.info(
        "Split execution completed",
        user_id=user_id,
        execution_id=execution.id,
        status=execution.status.value,
        trigger=trigger,
    )

    # Send notification (non-blocking)
    try:
        from app.modules.notifications.service import send_split_executed_email
        from sqlalchemy import select as sa_select
        from app.modules.users.models import User
        user_result = await db.execute(sa_select(User).where(User.id == user_id))
        user = user_result.scalar_one_or_none()
        if user:
            await send_split_executed_email(user.email, user.first_name, {
                "salary_amount_kobo": salary_amount_kobo,
                "total_allocated_kobo": execution.total_allocated_kobo,
                "total_transferred_kobo": execution.total_transferred_kobo,
                "remaining_kobo": execution.remaining_kobo,
                "status": execution.status.value,
            })
    except Exception as exc:
        logger.warning("Split notification failed", error=str(exc))

    return execution


async def handle_salary_webhook(
    db: AsyncSession,
    provider_reference: str,
    amount_kobo: int,
    user_id: str,
    settled_at: str,
    narration: str | None = None,
) -> SplitExecution:
    """
    Called by the webhook router when a confirmed salary credit arrives.
    Records the salary transaction then kicks off the automatic split.
    """
    from app.modules.ledger.service import record_salary_credit

    txn = await record_salary_credit(
        db=db,
        user_id=user_id,
        amount_kobo=amount_kobo,
        provider_reference=provider_reference,
        narration=narration or "Salary credit",
    )

    execution = await execute_split(
        db=db,
        user_id=user_id,
        salary_transaction_id=txn.id,
        salary_amount_kobo=amount_kobo,
        trigger="automatic",
    )

    # Notify salary received
    try:
        from app.modules.notifications.service import send_salary_received_email
        from sqlalchemy import select as sa_select
        from app.modules.users.models import User
        user_result = await db.execute(sa_select(User).where(User.id == user_id))
        user = user_result.scalar_one_or_none()
        if user:
            await send_salary_received_email(user.email, user.first_name, amount_kobo)
    except Exception as exc:
        logger.warning("Salary received notification failed", error=str(exc))

    return execution


async def run_now(db: AsyncSession, user_id: str) -> SplitExecution:
    """
    Manual Run Now — splits eligible unallocated salary funds.
    Finds the most recent salary transaction that hasn't been split yet.
    """
    from app.modules.ledger.service import get_salary_account_balance_kobo

    available = await get_salary_account_balance_kobo(db, user_id)
    if available <= 0:
        raise NoEligibleFundsError()

    # Find the latest unexecuted salary transaction
    sub = select(SplitExecution.salary_transaction_id)
    result = await db.execute(
        select(Transaction).where(
            Transaction.user_id == user_id,
            Transaction.transaction_type == "salary_credit",
            Transaction.status == TransactionStatus.SUCCESSFUL,
            Transaction.id.not_in(sub),
        ).order_by(Transaction.created_at.desc()).limit(1)
    )
    salary_txn = result.scalar_one_or_none()

    if salary_txn is None:
        # No unexecuted salary transaction — still run against available balance
        # by creating a synthetic reference to prevent duplicate tracking issues.
        # Use the most recent salary transaction and treat this as a manual top-up split.
        result2 = await db.execute(
            select(Transaction).where(
                Transaction.user_id == user_id,
                Transaction.transaction_type == "salary_credit",
                Transaction.status == TransactionStatus.SUCCESSFUL,
            ).order_by(Transaction.created_at.desc()).limit(1)
        )
        salary_txn = result2.scalar_one_or_none()
        if salary_txn is None:
            raise NoEligibleFundsError()

    return await execute_split(
        db=db,
        user_id=user_id,
        salary_transaction_id=salary_txn.id,
        salary_amount_kobo=salary_txn.amount_kobo,
        trigger="manual",
    )


async def get_execution_history(
    db: AsyncSession,
    user_id: str,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[SplitExecution], int]:
    from sqlalchemy import func

    count_result = await db.execute(
        select(func.count()).select_from(SplitExecution).where(
            SplitExecution.user_id == user_id
        )
    )
    total = count_result.scalar_one()

    result = await db.execute(
        select(SplitExecution)
        .where(SplitExecution.user_id == user_id)
        .order_by(SplitExecution.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(result.scalars().all()), total


async def get_execution_detail(
    db: AsyncSession,
    user_id: str,
    execution_id: str,
) -> SplitExecution:
    result = await db.execute(
        select(SplitExecution).where(
            SplitExecution.id == execution_id,
            SplitExecution.user_id == user_id,
        )
    )
    execution = result.scalar_one_or_none()
    if execution is None:
        raise NotFoundError("Split execution")
    return execution


# ── Private helpers ───────────────────────────────────────────

async def _resolve_destination_name(
    db: AsyncSession,
    destination_type: DestinationType,
    destination_id: str,
) -> str:
    if destination_type == DestinationType.WALLET:
        from app.modules.wallets.models import Wallet
        result = await db.execute(select(Wallet).where(Wallet.id == destination_id))
        w = result.scalar_one_or_none()
        return w.name if w else "Unknown Wallet"
    else:
        from app.modules.beneficiaries.models import Beneficiary
        result = await db.execute(
            select(Beneficiary).where(Beneficiary.id == destination_id)
        )
        b = result.scalar_one_or_none()
        return b.name if b else "Unknown Beneficiary"


async def _process_wallet_allocation(
    db: AsyncSession,
    user_id: str,
    wallet_id: str,
    amount_kobo: int,
    rule_id: str | None = None,
) -> Transaction:
    from app.modules.ledger.service import record_wallet_allocation
    return await record_wallet_allocation(
        db=db,
        user_id=user_id,
        wallet_id=wallet_id,
        amount_kobo=amount_kobo,
        split_rule_id=rule_id,
    )


async def _process_beneficiary_transfer(
    db: AsyncSession,
    user_id: str,
    beneficiary_id: str,
    amount_kobo: int,
    beneficiary_name: str,
    execution_id: str,
) -> Transaction:
    from app.modules.ledger.service import record_beneficiary_transfer
    from app.modules.beneficiaries.models import Beneficiary
    from app.providers.provider_factory import get_payout_provider

    result = await db.execute(
        select(Beneficiary).where(Beneficiary.id == beneficiary_id)
    )
    beneficiary = result.scalar_one_or_none()

    # Idempotency key: unique per beneficiary + execution
    idempotency_key = f"split-{execution_id}-{beneficiary_id}"

    txn = await record_beneficiary_transfer(
        db=db,
        user_id=user_id,
        beneficiary_id=beneficiary_id,
        amount_kobo=amount_kobo,
        idempotency_key=idempotency_key,
        narration=beneficiary.narration if beneficiary else f"PaySplit to {beneficiary_name}",
    )

    # Initiate the actual transfer via the payout provider
    if beneficiary and beneficiary.provider_recipient_code:
        try:
            payout_provider = get_payout_provider()
            transfer_result = await payout_provider.initiate_transfer(
                idempotency_key=idempotency_key,
                amount_kobo=amount_kobo,
                recipient_code=beneficiary.provider_recipient_code,
                narration=beneficiary.narration or f"PaySplit to {beneficiary_name}",
                metadata={
                    "user_id": user_id,
                    "execution_id": execution_id,
                    "beneficiary_id": beneficiary_id,
                },
            )
            # Update transaction with provider reference and status
            from app.modules.ledger.service import update_transaction_status
            await update_transaction_status(
                db=db,
                transaction_id=txn.id,
                new_status=transfer_result.status,
                provider_reference=transfer_result.provider_reference,
                failure_reason=transfer_result.failure_reason,
            )
        except Exception as exc:
            logger.error(
                "Transfer initiation failed",
                beneficiary_id=beneficiary_id,
                error=str(exc),
            )
            from app.modules.ledger.service import update_transaction_status
            from app.core.enums import TransactionStatus
            await update_transaction_status(
                db=db,
                transaction_id=txn.id,
                new_status=TransactionStatus.FAILED,
                failure_reason=str(exc),
            )

    return txn
