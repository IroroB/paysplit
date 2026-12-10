import calendar
import json
from datetime import UTC, date, datetime

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import KYCIdentifierType, KYCStatus, VirtualAccountStatus
from app.core.exceptions import NotFoundError, ProviderError
from app.modules.admin.models import AuditLog
from app.modules.users.models import KYCRecord, User, VirtualAccount
from app.modules.users.schemas import (
    KYCSubmitRequest,
    SetupProfileRequest,
    UpdateProfileRequest,
)
from app.providers.base_kyc import BaseKYCProvider
from app.providers.base_virtual_account import BaseVirtualAccountProvider

logger = structlog.get_logger(__name__)


async def get_user_by_id(db: AsyncSession, user_id: str) -> User:
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise NotFoundError("User")
    return user


async def setup_profile(
    db: AsyncSession,
    user_id: str,
    data: SetupProfileRequest,
) -> User:
    user = await get_user_by_id(db, user_id)
    user.country_code = data.country_code
    user.phone_number = data.phone_number
    db.add(AuditLog(
        user_id=user.id,
        action="profile_setup",
        resource_type="user",
        resource_id=user.id,
    ))
    logger.info("Profile set up", user_id=user.id)
    return user


async def update_profile(
    db: AsyncSession,
    user_id: str,
    data: UpdateProfileRequest,
) -> User:
    user = await get_user_by_id(db, user_id)
    if data.first_name is not None:
        user.first_name = data.first_name.strip()
    if data.last_name is not None:
        user.last_name = data.last_name.strip()
    if data.phone_number is not None:
        user.phone_number = data.phone_number.strip()
    if data.country_code is not None:
        user.country_code = data.country_code.upper()
    return user


async def submit_kyc(
    db: AsyncSession,
    user_id: str,
    data: KYCSubmitRequest,
    kyc_provider: BaseKYCProvider,
    va_provider: BaseVirtualAccountProvider,
) -> KYCRecord:
    user = await get_user_by_id(db, user_id)

    # Load or create KYC record
    result = await db.execute(select(KYCRecord).where(KYCRecord.user_id == user_id))
    kyc = result.scalar_one_or_none()
    if kyc is None:
        kyc = KYCRecord(user_id=user_id)
        db.add(kyc)

    kyc.identifier_type = data.identifier_type
    kyc.identifier_value = data.identifier_value
    kyc.provider = "dojah"
    kyc.identity_status = KYCStatus.IN_PROGRESS
    kyc.submitted_at = datetime.now(UTC)
    user.kyc_status = KYCStatus.IN_PROGRESS
    await db.flush()

    # Call the KYC provider
    try:
        if data.identifier_type == KYCIdentifierType.NIN:
            result_kyc = await kyc_provider.verify_nin(data.identifier_value, user_id)
        else:
            result_kyc = await kyc_provider.verify_bvn(data.identifier_value, user_id)
    except ProviderError:
        kyc.identity_status = KYCStatus.ACTION_REQUIRED
        user.kyc_status = KYCStatus.ACTION_REQUIRED
        raise

    kyc.provider_reference = result_kyc.provider_reference
    kyc.identity_status = result_kyc.status
    kyc.raw_provider_response = json.dumps(result_kyc.raw_response)
    kyc.failure_reason = result_kyc.failure_reason
    kyc.reviewed_at = datetime.now(UTC)

    if result_kyc.status == KYCStatus.APPROVED:
        user.kyc_status = KYCStatus.APPROVED
        # Provision virtual account if not already done
        await _ensure_virtual_account(db, user, va_provider)
        try:
            from app.modules.notifications.service import send_kyc_approved_email
            await send_kyc_approved_email(user.email, user.first_name)
        except Exception as exc:
            logger.warning("Failed to send KYC approved email", user_id=user.id, error=str(exc))
    elif result_kyc.status == KYCStatus.REJECTED:
        user.kyc_status = KYCStatus.REJECTED
        try:
            from app.modules.notifications.service import send_kyc_rejected_email
            await send_kyc_rejected_email(
                user.email, user.first_name, result_kyc.failure_reason or "Verification failed."
            )
        except Exception as exc:
            logger.warning("Failed to send KYC rejected email", user_id=user.id, error=str(exc))
    else:
        user.kyc_status = result_kyc.status

    db.add(AuditLog(
        user_id=user.id,
        action="kyc_submitted",
        resource_type="kyc_record",
        resource_id=kyc.id,
        detail=f"identifier_type={data.identifier_type.value} status={result_kyc.status.value}",
    ))

    logger.info("KYC submitted", user_id=user.id, status=result_kyc.status.value)
    return kyc


async def initiate_liveness(
    db: AsyncSession,
    user_id: str,
    kyc_provider: BaseKYCProvider,
    redirect_url: str,
) -> dict:
    result = await db.execute(select(KYCRecord).where(KYCRecord.user_id == user_id))
    kyc = result.scalar_one_or_none()
    if kyc is None:
        kyc = KYCRecord(user_id=user_id)
        db.add(kyc)

    session_data = await kyc_provider.initiate_liveness(user_id, redirect_url)
    kyc.liveness_status = "pending"
    kyc.liveness_provider_reference = session_data.get("session_id")

    logger.info("Liveness initiated", user_id=user_id)
    return session_data


async def handle_kyc_webhook(
    db: AsyncSession,
    payload: dict,
    signature: str,
    kyc_provider: BaseKYCProvider,
    va_provider: BaseVirtualAccountProvider,
) -> None:
    normalised = await kyc_provider.handle_webhook(payload, signature)
    reference = normalised.get("reference", "")
    new_status: KYCStatus = normalised.get("status", KYCStatus.PENDING_REVIEW)

    # Find the KYC record by provider reference
    result = await db.execute(
        select(KYCRecord).where(KYCRecord.provider_reference == reference)
    )
    kyc = result.scalar_one_or_none()
    if kyc is None:
        logger.warning("KYC webhook: no matching record", reference=reference)
        return

    result_user = await db.execute(select(User).where(User.id == kyc.user_id))
    user = result_user.scalar_one_or_none()
    if user is None:
        return

    kyc.identity_status = new_status
    kyc.reviewed_at = datetime.now(UTC)
    user.kyc_status = new_status

    if new_status == KYCStatus.APPROVED:
        await _ensure_virtual_account(db, user, va_provider)
        try:
            from app.modules.notifications.service import send_kyc_approved_email
            await send_kyc_approved_email(user.email, user.first_name)
        except Exception as exc:
            logger.warning("Notification failed", error=str(exc))
    elif new_status == KYCStatus.REJECTED:
        try:
            from app.modules.notifications.service import send_kyc_rejected_email
            await send_kyc_rejected_email(
                user.email, user.first_name, kyc.failure_reason or "Verification failed."
            )
        except Exception as exc:
            logger.warning("Notification failed", error=str(exc))

    logger.info("KYC webhook processed", user_id=user.id, status=new_status.value)


async def _ensure_virtual_account(
    db: AsyncSession,
    user: User,
    va_provider: BaseVirtualAccountProvider,
) -> VirtualAccount:
    """Provision a virtual account if the user doesn't already have an active one."""
    result = await db.execute(
        select(VirtualAccount).where(VirtualAccount.user_id == user.id)
    )
    existing = result.scalar_one_or_none()
    if existing and existing.status == VirtualAccountStatus.ACTIVE:
        return existing

    try:
        details = await va_provider.create_virtual_account(
            user_id=user.id,
            email=user.email,
            first_name=user.first_name,
            last_name=user.last_name,
            phone=user.phone_number or "",
        )
    except ProviderError as exc:
        logger.error("Virtual account provisioning failed", user_id=user.id, error=str(exc))
        va = existing or VirtualAccount(user_id=user.id, account_number="", account_name="",
                                        bank_name="", bank_code="", provider_reference="")
        va.status = VirtualAccountStatus.FAILED
        db.add(va)
        return va

    if existing:
        existing.account_number = details.account_number
        existing.account_name = details.account_name
        existing.bank_name = details.bank_name
        existing.bank_code = details.bank_code
        existing.provider_reference = details.provider_reference
        existing.status = VirtualAccountStatus.ACTIVE
        logger.info("Virtual account updated", user_id=user.id)
        return existing

    va = VirtualAccount(
        user_id=user.id,
        account_number=details.account_number,
        account_name=details.account_name,
        bank_name=details.bank_name,
        bank_code=details.bank_code,
        provider_reference=details.provider_reference,
        status=VirtualAccountStatus.ACTIVE,
    )
    db.add(va)
    logger.info("Virtual account provisioned", user_id=user.id,
                account_number=details.account_number)
    return va


async def provision_virtual_account(
    db: AsyncSession,
    user: User,
    va_provider: BaseVirtualAccountProvider,
) -> VirtualAccount:
    return await _ensure_virtual_account(db, user, va_provider)


async def set_expected_salary_day(
    db: AsyncSession,
    user_id: str,
    day: int,
) -> User:
    user = await get_user_by_id(db, user_id)
    user.expected_salary_day = day
    logger.info("Expected salary day set", user_id=user_id, day=day)
    return user


def get_next_expected_salary_date(user: User) -> date | None:
    """
    Return the next calendar date on which the user expects their salary.
    If the user's expected day does not exist in a given month, the last day
    of that month is used. This is a pure calculation — no I/O.
    """
    if user.expected_salary_day is None:
        return None

    today = date.today()
    day = user.expected_salary_day

    def salary_date_for_month(year: int, month: int) -> date:
        last_day = calendar.monthrange(year, month)[1]
        actual_day = min(day, last_day)
        return date(year, month, actual_day)

    candidate = salary_date_for_month(today.year, today.month)
    if candidate >= today:
        return candidate

    # Move to next month
    if today.month == 12:
        return salary_date_for_month(today.year + 1, 1)
    return salary_date_for_month(today.year, today.month + 1)
