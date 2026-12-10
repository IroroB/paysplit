from fastapi import APIRouter, Depends

from app.core.dependencies import DBSession, VerifiedUser
from app.modules.beneficiaries import service
from app.modules.beneficiaries.schemas import (
    AccountLookupRequest,
    AccountLookupResponse,
    BankResponse,
    BeneficiaryCreateRequest,
    BeneficiaryResponse,
    BeneficiaryUpdateRequest,
)
from app.modules.split_rules.models import SplitRule
from app.providers.provider_factory import get_payout_provider

router = APIRouter(prefix="/beneficiaries", tags=["Beneficiaries"])


async def _has_rule(db, beneficiary_id: str, user_id: str) -> bool:
    from sqlalchemy import select
    from app.core.enums import DestinationType
    result = await db.execute(
        select(SplitRule).where(
            SplitRule.destination_id == beneficiary_id,
            SplitRule.destination_type == DestinationType.BENEFICIARY,
            SplitRule.user_id == user_id,
        )
    )
    return result.scalar_one_or_none() is not None


@router.get("/banks", response_model=list[BankResponse])
async def list_banks(
    current_user: VerifiedUser,
    payout_provider=Depends(get_payout_provider),
):
    banks = await service.list_banks(payout_provider)
    return [{"name": b.get("name", ""), "code": b.get("code", "")} for b in banks]


@router.post("/lookup", response_model=AccountLookupResponse)
async def lookup_account(
    data: AccountLookupRequest,
    current_user: VerifiedUser,
    payout_provider=Depends(get_payout_provider),
):
    result = await service.lookup_account(
        data.account_number, data.bank_code, payout_provider
    )
    return AccountLookupResponse(
        account_number=result.account_number,
        account_name=result.account_name,
        bank_code=result.bank_code,
    )


@router.get("/", response_model=list[BeneficiaryResponse])
async def list_beneficiaries(db: DBSession, current_user: VerifiedUser):
    beneficiaries = await service.list_beneficiaries(db, current_user.id)
    result = []
    for b in beneficiaries:
        has_rule = await _has_rule(db, b.id, current_user.id)
        result.append(BeneficiaryResponse.from_beneficiary(b, has_rule=has_rule))
    return result


@router.post("/", response_model=BeneficiaryResponse, status_code=201)
async def create_beneficiary(
    data: BeneficiaryCreateRequest,
    db: DBSession,
    current_user: VerifiedUser,
    payout_provider=Depends(get_payout_provider),
):
    b = await service.create_beneficiary(db, current_user.id, data, payout_provider)
    return BeneficiaryResponse.from_beneficiary(b, has_rule=False)


@router.get("/{beneficiary_id}", response_model=BeneficiaryResponse)
async def get_beneficiary(
    beneficiary_id: str,
    db: DBSession,
    current_user: VerifiedUser,
):
    b = await service.get_beneficiary(db, current_user.id, beneficiary_id)
    has_rule = await _has_rule(db, beneficiary_id, current_user.id)
    return BeneficiaryResponse.from_beneficiary(b, has_rule=has_rule)


@router.patch("/{beneficiary_id}", response_model=BeneficiaryResponse)
async def update_beneficiary(
    beneficiary_id: str,
    data: BeneficiaryUpdateRequest,
    db: DBSession,
    current_user: VerifiedUser,
):
    b = await service.update_beneficiary(db, current_user.id, beneficiary_id, data)
    has_rule = await _has_rule(db, beneficiary_id, current_user.id)
    return BeneficiaryResponse.from_beneficiary(b, has_rule=has_rule)


@router.delete("/{beneficiary_id}", status_code=204)
async def delete_beneficiary(
    beneficiary_id: str,
    db: DBSession,
    current_user: VerifiedUser,
):
    await service.delete_beneficiary(db, current_user.id, beneficiary_id)
