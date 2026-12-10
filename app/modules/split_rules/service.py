import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import DestinationType, SplitRuleStatus
from app.core.exceptions import DuplicateRuleError, NotFoundError
from app.modules.split_rules.models import SplitRule
from app.modules.split_rules.schemas import SplitRuleCreateRequest, SplitRuleUpdateRequest

logger = structlog.get_logger(__name__)


async def resolve_destination_name(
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


async def _verify_destination_belongs_to_user(
    db: AsyncSession,
    user_id: str,
    destination_type: DestinationType,
    destination_id: str,
) -> None:
    if destination_type == DestinationType.WALLET:
        from app.modules.wallets.models import Wallet
        result = await db.execute(
            select(Wallet).where(
                Wallet.id == destination_id,
                Wallet.user_id == user_id,
                Wallet.is_active.is_(True),
            )
        )
        if result.scalar_one_or_none() is None:
            raise NotFoundError("Wallet")
    else:
        from app.modules.beneficiaries.models import Beneficiary
        result = await db.execute(
            select(Beneficiary).where(
                Beneficiary.id == destination_id,
                Beneficiary.user_id == user_id,
                Beneficiary.is_active.is_(True),
            )
        )
        if result.scalar_one_or_none() is None:
            raise NotFoundError("Beneficiary")


async def _check_no_existing_rule(
    db: AsyncSession,
    user_id: str,
    destination_type: DestinationType,
    destination_id: str,
    exclude_rule_id: str | None = None,
) -> None:
    query = select(SplitRule).where(
        SplitRule.destination_id == destination_id,
        SplitRule.destination_type == destination_type,
        SplitRule.user_id == user_id,
    )
    if exclude_rule_id:
        query = query.where(SplitRule.id != exclude_rule_id)
    result = await db.execute(query)
    if result.scalar_one_or_none() is not None:
        raise DuplicateRuleError()


async def create_rule(
    db: AsyncSession,
    user_id: str,
    data: SplitRuleCreateRequest,
) -> SplitRule:
    await _verify_destination_belongs_to_user(
        db, user_id, data.destination_type, data.destination_id
    )
    await _check_no_existing_rule(
        db, user_id, data.destination_type, data.destination_id
    )

    rule = SplitRule(
        user_id=user_id,
        name=data.name,
        destination_type=data.destination_type,
        destination_id=data.destination_id,
        allocation_method=data.allocation_method,
        allocation_value=data.allocation_value,
        priority=data.priority,
        status=SplitRuleStatus.DRAFT,
    )
    db.add(rule)
    await db.flush()
    logger.info("Split rule created", user_id=user_id, rule_id=rule.id)
    return rule


async def activate_rule(db: AsyncSession, user_id: str, rule_id: str) -> SplitRule:
    rule = await get_rule(db, user_id, rule_id)
    rule.status = SplitRuleStatus.ACTIVE
    logger.info("Split rule activated", rule_id=rule_id)
    return rule


async def list_rules(
    db: AsyncSession,
    user_id: str,
    status_filter: SplitRuleStatus | None = None,
) -> list[SplitRule]:
    query = select(SplitRule).where(SplitRule.user_id == user_id)
    if status_filter is not None:
        query = query.where(SplitRule.status == status_filter)
    query = query.order_by(SplitRule.priority.asc(), SplitRule.created_at.asc())
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_rule(db: AsyncSession, user_id: str, rule_id: str) -> SplitRule:
    result = await db.execute(
        select(SplitRule).where(
            SplitRule.id == rule_id,
            SplitRule.user_id == user_id,
        )
    )
    rule = result.scalar_one_or_none()
    if rule is None:
        raise NotFoundError("Split rule")
    return rule


async def update_rule(
    db: AsyncSession,
    user_id: str,
    rule_id: str,
    data: SplitRuleUpdateRequest,
) -> SplitRule:
    rule = await get_rule(db, user_id, rule_id)
    if data.name is not None:
        rule.name = data.name.strip()
    if data.allocation_method is not None:
        rule.allocation_method = data.allocation_method
    if data.allocation_value is not None:
        rule.allocation_value = data.allocation_value
    if data.priority is not None:
        rule.priority = data.priority
    if data.status is not None:
        rule.status = data.status
    return rule


async def pause_rule(db: AsyncSession, user_id: str, rule_id: str) -> SplitRule:
    rule = await get_rule(db, user_id, rule_id)
    rule.status = SplitRuleStatus.PAUSED
    return rule


async def resume_rule(db: AsyncSession, user_id: str, rule_id: str) -> SplitRule:
    rule = await get_rule(db, user_id, rule_id)
    rule.status = SplitRuleStatus.ACTIVE
    return rule


async def delete_rule(db: AsyncSession, user_id: str, rule_id: str) -> None:
    rule = await get_rule(db, user_id, rule_id)
    # Set to DRAFT rather than hard-delete to preserve SplitRuleExecution history
    rule.status = SplitRuleStatus.DRAFT
    logger.info("Split rule deleted (set to draft)", rule_id=rule_id)
