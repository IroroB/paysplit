from fastapi import APIRouter

from app.core.dependencies import DBSession, EligibleUser, VerifiedUser
from app.modules.split_rules.models import SplitRule
from app.modules.wallets import service
from app.modules.wallets.schemas import (
    MoveToSalaryRequest,
    WalletCreateRequest,
    WalletDetailResponse,
    WalletResponse,
    WalletUpdateRequest,
)
from app.modules.transactions.schemas import TransactionResponse

router = APIRouter(prefix="/wallets", tags=["Wallets"])


async def _has_rule(db, wallet_id: str, user_id: str) -> bool:
    from sqlalchemy import select
    from app.core.enums import DestinationType
    result = await db.execute(
        select(SplitRule).where(
            SplitRule.destination_id == wallet_id,
            SplitRule.destination_type == DestinationType.WALLET,
            SplitRule.user_id == user_id,
        )
    )
    return result.scalar_one_or_none() is not None


@router.get("/", response_model=list[WalletResponse])
async def list_wallets(db: DBSession, current_user: VerifiedUser):
    wallets = await service.list_wallets(db, current_user.id)
    result = []
    for w in wallets:
        has_rule = await _has_rule(db, w.id, current_user.id)
        result.append(WalletResponse.from_wallet(w, has_rule=has_rule))
    return result


@router.post("/", response_model=WalletResponse, status_code=201)
async def create_wallet(
    data: WalletCreateRequest,
    db: DBSession,
    current_user: VerifiedUser,
):
    """
    Wallet creation is a configuration action — allowed before KYC approval.
    Per the PRD: users can create Wallets while unverified at the KYC level.
    """
    wallet = await service.create_wallet(db, current_user.id, data)
    return WalletResponse.from_wallet(wallet, has_rule=False)


@router.get("/{wallet_id}", response_model=WalletDetailResponse)
async def get_wallet(wallet_id: str, db: DBSession, current_user: VerifiedUser):
    wallet = await service.get_wallet(db, current_user.id, wallet_id)
    summary = await service.get_wallet_summary(db, current_user.id, wallet_id)
    has_rule = await _has_rule(db, wallet_id, current_user.id)
    response = WalletDetailResponse.from_wallet(wallet, has_rule=has_rule)
    response.total_allocated_kobo = summary["total_allocated_kobo"]
    response.total_moved_to_salary_kobo = summary["total_moved_to_salary_kobo"]
    return response


@router.patch("/{wallet_id}", response_model=WalletResponse)
async def update_wallet(
    wallet_id: str,
    data: WalletUpdateRequest,
    db: DBSession,
    current_user: VerifiedUser,
):
    wallet = await service.update_wallet(db, current_user.id, wallet_id, data)
    has_rule = await _has_rule(db, wallet_id, current_user.id)
    return WalletResponse.from_wallet(wallet, has_rule=has_rule)


@router.delete("/{wallet_id}", status_code=204)
async def delete_wallet(
    wallet_id: str,
    db: DBSession,
    current_user: VerifiedUser,
):
    await service.delete_wallet(db, current_user.id, wallet_id)


@router.post("/{wallet_id}/move-to-salary", response_model=TransactionResponse)
async def move_to_salary(
    wallet_id: str,
    data: MoveToSalaryRequest,
    db: DBSession,
    current_user: EligibleUser,
):
    """
    Move eligible funds from a Wallet back to the salary account.
    Requires full eligibility (KYC approved + active salary account).
    """
    txn = await service.move_to_salary(db, current_user.id, wallet_id, data.amount_kobo)
    return txn
