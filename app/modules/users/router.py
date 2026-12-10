from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select

from app.config import get_settings
from app.core.dependencies import (
    CurrentUser,
    DBSession,
    KYCApprovedUser,
    VerifiedUser,
    get_current_user,
    get_current_verified_user,
)
from app.modules.users import service
from app.modules.users.dashboard import get_dashboard
from app.modules.users.schemas import (
    ExpectedSalaryDateRequest,
    ExpectedSalaryDateResponse,
    KYCStatusResponse,
    KYCSubmitRequest,
    LivenessInitResponse,
    SetupProfileRequest,
    UpdateProfileRequest,
    UserProfileResponse,
    VirtualAccountResponse,
)
from app.providers.provider_factory import get_kyc_provider, get_virtual_account_provider

router = APIRouter(prefix="/users", tags=["Users"])
settings = get_settings()


@router.get("/dashboard")
async def dashboard(db: DBSession, current_user: VerifiedUser):
    """
    Full dashboard summary (FR-21): salary account, balances, allocations,
    wallets, next expected dates, recent activity, onboarding prompts.
    """
    return await get_dashboard(db, current_user)


@router.get("/me", response_model=UserProfileResponse)
async def get_profile(current_user: VerifiedUser):
    return current_user


@router.patch("/me", response_model=UserProfileResponse)
async def update_profile(
    data: UpdateProfileRequest,
    db: DBSession,
    current_user: VerifiedUser,
):
    return await service.update_profile(db, current_user.id, data)


@router.post("/me/profile-setup", response_model=UserProfileResponse)
async def setup_profile(
    data: SetupProfileRequest,
    db: DBSession,
    current_user: CurrentUser,
):
    """
    Allowed before KYC — the user must be able to set up country and phone
    as part of the onboarding flow after email verification.
    """
    return await service.setup_profile(db, current_user.id, data)


@router.get("/me/kyc-status", response_model=KYCStatusResponse)
async def get_kyc_status(db: DBSession, current_user: VerifiedUser):
    from app.modules.users.models import KYCRecord
    result = await db.execute(
        select(KYCRecord).where(KYCRecord.user_id == current_user.id)
    )
    kyc = result.scalar_one_or_none()
    if kyc is None:
        return KYCStatusResponse(
            kyc_status=current_user.kyc_status,
            identity_status=current_user.kyc_status,
            liveness_status="not_started",
            failure_reason=None,
            submitted_at=None,
        )
    return KYCStatusResponse(
        kyc_status=current_user.kyc_status,
        identity_status=kyc.identity_status,
        liveness_status=kyc.liveness_status,
        failure_reason=kyc.failure_reason,
        submitted_at=kyc.submitted_at,
    )


@router.post("/me/kyc", response_model=KYCStatusResponse)
async def submit_kyc(
    data: KYCSubmitRequest,
    db: DBSession,
    current_user: VerifiedUser,
    kyc_provider=Depends(get_kyc_provider),
    va_provider=Depends(get_virtual_account_provider),
):
    kyc = await service.submit_kyc(db, current_user.id, data, kyc_provider, va_provider)
    return KYCStatusResponse(
        kyc_status=current_user.kyc_status,
        identity_status=kyc.identity_status,
        liveness_status=kyc.liveness_status,
        failure_reason=kyc.failure_reason,
        submitted_at=kyc.submitted_at,
    )


@router.post("/me/kyc/liveness", response_model=LivenessInitResponse)
async def initiate_liveness(
    db: DBSession,
    current_user: VerifiedUser,
    request: Request,
    kyc_provider=Depends(get_kyc_provider),
):
    redirect_url = f"{settings.frontend_url}/kyc/liveness-complete"
    session_data = await service.initiate_liveness(
        db, current_user.id, kyc_provider, redirect_url
    )
    return LivenessInitResponse(
        session_id=session_data.get("session_id", ""),
        widget_url=session_data.get("widget_url", ""),
    )


@router.get("/me/salary-account", response_model=VirtualAccountResponse)
async def get_salary_account(db: DBSession, current_user: VerifiedUser):
    from app.modules.users.models import VirtualAccount
    from app.core.exceptions import NotFoundError
    result = await db.execute(
        select(VirtualAccount).where(VirtualAccount.user_id == current_user.id)
    )
    va = result.scalar_one_or_none()
    if va is None:
        raise NotFoundError("Salary account")
    return va


@router.post("/me/salary-account/provision", response_model=VirtualAccountResponse)
async def provision_salary_account(
    db: DBSession,
    current_user: KYCApprovedUser,
    va_provider=Depends(get_virtual_account_provider),
):
    va = await service.provision_virtual_account(db, current_user, va_provider)
    return va


@router.get("/me/expected-salary-date", response_model=ExpectedSalaryDateResponse)
async def get_expected_salary_date(current_user: VerifiedUser):
    next_date = service.get_next_expected_salary_date(current_user)
    return ExpectedSalaryDateResponse(
        expected_salary_day=current_user.expected_salary_day,
        next_expected_date=next_date,
    )


@router.put("/me/expected-salary-date", response_model=ExpectedSalaryDateResponse)
async def set_expected_salary_date(
    data: ExpectedSalaryDateRequest,
    db: DBSession,
    current_user: VerifiedUser,
):
    user = await service.set_expected_salary_day(db, current_user.id, data.expected_salary_day)
    next_date = service.get_next_expected_salary_date(user)
    return ExpectedSalaryDateResponse(
        expected_salary_day=user.expected_salary_day,
        next_expected_date=next_date,
    )
