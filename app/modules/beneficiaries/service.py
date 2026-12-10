import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import DestinationType, SplitRuleStatus
from app.core.exceptions import NotFoundError
from app.modules.beneficiaries.models import Beneficiary
from app.modules.beneficiaries.schemas import BeneficiaryCreateRequest, BeneficiaryUpdateRequest
from app.providers.base_payout import BasePayoutProvider, BankAccountLookupResult

logger = structlog.get_logger(__name__)


async def lookup_account(
    account_number: str,
    bank_code: str,
    payout_provider: BasePayoutProvider,
) -> BankAccountLookupResult:
    return await payout_provider.lookup_account(account_number, bank_code)


async def list_banks(payout_provider: BasePayoutProvider) -> list[dict]:
    return await payout_provider.list_banks()


async def create_beneficiary(
    db: AsyncSession,
    user_id: str,
    data: BeneficiaryCreateRequest,
    payout_provider: BasePayoutProvider,
) -> Beneficiary:
    # Resolve account name via the provider
    lookup = await payout_provider.lookup_account(data.account_number, data.bank_code)
    account_name = lookup.account_name

    # Register with provider and get a reusable recipient code
    recipient_code = await payout_provider.create_transfer_recipient(
        account_name=account_name,
        account_number=data.account_number,
        bank_code=data.bank_code,
    )

    beneficiary = Beneficiary(
        user_id=user_id,
        name=data.name,
        category=data.category,
        bank_name=data.bank_name,
        bank_code=data.bank_code,
        account_number=data.account_number,
        account_name=account_name,
        provider_recipient_code=recipient_code,
        narration=data.narration,
    )
    db.add(beneficiary)
    await db.flush()
    logger.info("Beneficiary created", user_id=user_id, beneficiary_id=beneficiary.id)
    return beneficiary


async def list_beneficiaries(db: AsyncSession, user_id: str) -> list[Beneficiary]:
    result = await db.execute(
        select(Beneficiary)
        .where(Beneficiary.user_id == user_id, Beneficiary.is_active.is_(True))
        .order_by(Beneficiary.created_at.asc())
    )
    return list(result.scalars().all())


async def get_beneficiary(
    db: AsyncSession, user_id: str, beneficiary_id: str
) -> Beneficiary:
    result = await db.execute(
        select(Beneficiary).where(
            Beneficiary.id == beneficiary_id,
            Beneficiary.user_id == user_id,
        )
    )
    b = result.scalar_one_or_none()
    if b is None:
        raise NotFoundError("Beneficiary")
    return b


async def update_beneficiary(
    db: AsyncSession,
    user_id: str,
    beneficiary_id: str,
    data: BeneficiaryUpdateRequest,
) -> Beneficiary:
    b = await get_beneficiary(db, user_id, beneficiary_id)
    if data.name is not None:
        b.name = data.name.strip()
    if data.category is not None:
        b.category = data.category
    if data.narration is not None:
        b.narration = data.narration
    return b


async def delete_beneficiary(
    db: AsyncSession,
    user_id: str,
    beneficiary_id: str,
) -> None:
    b = await get_beneficiary(db, user_id, beneficiary_id)

    # Pause any linked split rule
    from app.modules.split_rules.models import SplitRule
    rule_result = await db.execute(
        select(SplitRule).where(
            SplitRule.destination_id == beneficiary_id,
            SplitRule.destination_type == DestinationType.BENEFICIARY,
            SplitRule.user_id == user_id,
        )
    )
    rule = rule_result.scalar_one_or_none()
    if rule and rule.status == SplitRuleStatus.ACTIVE:
        rule.status = SplitRuleStatus.PAUSED

    b.is_active = False
    logger.info("Beneficiary deleted", user_id=user_id, beneficiary_id=beneficiary_id)
