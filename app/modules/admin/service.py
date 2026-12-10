import structlog
from jose import JWTError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.enums import KYCStatus, TransactionStatus, TransactionType, VirtualAccountStatus
from app.core.exceptions import (
    ForbiddenError,
    InvalidCredentialsError,
    InvalidTokenError,
    NotFoundError,
    RateLimitError,
    VirtualAccountRequiredError,
)
from app.core.security import (
    TOKEN_TYPE_ADMIN_RESET,
    create_admin_access_token,
    create_admin_reset_token,
    decode_token,
    hash_password,
    validate_token_type,
    verify_password,
)
from app.modules.admin.models import Admin, AuditLog
from app.modules.admin.schemas import (
    AdminLoginRequest,
    AdminProfileUpdateRequest,
    PayInRequest,
)

logger = structlog.get_logger(__name__)
settings = get_settings()


async def admin_login(
    db: AsyncSession,
    data: AdminLoginRequest,
    ip_address: str | None = None,
) -> str:
    result = await db.execute(select(Admin).where(Admin.email == data.email.lower()))
    admin = result.scalar_one_or_none()

    if admin is None or not verify_password(data.password, admin.hashed_password):
        raise InvalidCredentialsError()
    if not admin.is_active:
        raise ForbiddenError()

    token = create_admin_access_token(admin.id)

    db.add(AuditLog(
        admin_id=admin.id,
        action="admin_login",
        resource_type="admin",
        resource_id=admin.id,
        ip_address=ip_address,
    ))

    logger.info("Admin logged in", admin_id=admin.id)
    return token


async def admin_forgot_password(db: AsyncSession, redis, email: str) -> None:
    rate_key = f"admin_forgot_pw:{email.lower()}"
    if await redis.get(rate_key):
        raise RateLimitError()
    await redis.setex(rate_key, 60, "1")

    result = await db.execute(select(Admin).where(Admin.email == email.lower()))
    admin = result.scalar_one_or_none()
    if admin is None:
        return  # Silent — prevents enumeration

    token = create_admin_reset_token(admin.id)
    reset_link = f"{settings.frontend_url}/admin/reset-password?token={token}"

    try:
        from app.modules.notifications.service import send_password_reset_email
        await send_password_reset_email(admin.email, admin.first_name, reset_link)
    except Exception as exc:
        logger.warning("Admin reset email failed", admin_id=admin.id, error=str(exc))


async def admin_reset_password(
    db: AsyncSession, redis, token: str, new_password: str
) -> None:
    used_key = f"used_admin_token:{token}"
    if await redis.get(used_key):
        raise InvalidTokenError()

    try:
        payload = decode_token(token, secret=settings.admin_secret_key)
        validate_token_type(payload, TOKEN_TYPE_ADMIN_RESET)
        admin_id: str = payload.get("sub", "")
    except JWTError:
        raise InvalidTokenError()

    result = await db.execute(select(Admin).where(Admin.id == admin_id))
    admin = result.scalar_one_or_none()
    if admin is None:
        raise InvalidTokenError()

    await redis.setex(used_key, 7200, "1")
    admin.hashed_password = hash_password(new_password)

    db.add(AuditLog(
        admin_id=admin.id,
        action="admin_password_reset",
        resource_type="admin",
        resource_id=admin.id,
    ))


async def get_platform_stats(db: AsyncSession) -> dict:
    from app.modules.users.models import User
    total = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    verified = (await db.execute(
        select(func.count()).select_from(User).where(User.kyc_status == KYCStatus.APPROVED)
    )).scalar_one()

    from app.modules.transactions.models import Transaction
    total_salary = (await db.execute(
        select(func.coalesce(func.sum(Transaction.amount_kobo), 0)).where(
            Transaction.transaction_type == TransactionType.SALARY_CREDIT,
            Transaction.status == TransactionStatus.SUCCESSFUL,
        )
    )).scalar_one()

    return {
        "total_users": total,
        "verified_users": verified,
        "unverified_users": total - verified,
        "total_salary_paid_kobo": total_salary or 0,
    }


async def list_users(
    db: AsyncSession,
    search: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list, int]:
    from app.modules.users.models import User, VirtualAccount

    query = select(User)
    if search:
        from sqlalchemy import or_
        query = query.where(
            or_(
                User.email.ilike(f"%{search}%"),
                User.first_name.ilike(f"%{search}%"),
                User.last_name.ilike(f"%{search}%"),
            )
        )

    count_result = await db.execute(
        select(func.count()).select_from(query.subquery())
    )
    total = count_result.scalar_one()

    query = query.order_by(User.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(query)
    users = result.scalars().all()

    items = []
    for user in users:
        va_result = await db.execute(
            select(VirtualAccount).where(VirtualAccount.user_id == user.id)
        )
        va = va_result.scalar_one_or_none()
        eligible = (
            user.kyc_status == KYCStatus.APPROVED
            and va is not None
            and va.status == VirtualAccountStatus.ACTIVE
        )
        items.append({
            "id": user.id,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "email": user.email,
            "email_verified": user.email_verified,
            "kyc_status": user.kyc_status,
            "has_salary_account": va is not None,
            "salary_account_status": va.status if va else None,
            "created_at": user.created_at,
            "eligible_for_pay_in": eligible,
        })

    return items, total


async def get_user_detail(db: AsyncSession, user_id: str) -> dict:
    from app.modules.users.models import User, VirtualAccount
    from app.modules.wallets.models import Wallet
    from app.modules.beneficiaries.models import Beneficiary
    from app.modules.split_rules.models import SplitRule
    from app.modules.split_engine.models import SplitExecution

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise NotFoundError("User")

    va_result = await db.execute(
        select(VirtualAccount).where(VirtualAccount.user_id == user_id)
    )
    va = va_result.scalar_one_or_none()

    wallets_result = await db.execute(
        select(Wallet).where(Wallet.user_id == user_id, Wallet.is_active.is_(True))
    )
    wallets = wallets_result.scalars().all()

    bens_result = await db.execute(
        select(Beneficiary).where(Beneficiary.user_id == user_id, Beneficiary.is_active.is_(True))
    )
    beneficiaries = bens_result.scalars().all()

    rules_result = await db.execute(
        select(SplitRule).where(SplitRule.user_id == user_id)
        .order_by(SplitRule.priority.asc())
    )
    rules = rules_result.scalars().all()

    exec_result = await db.execute(
        select(SplitExecution).where(SplitExecution.user_id == user_id)
        .order_by(SplitExecution.created_at.desc()).limit(10)
    )
    executions = exec_result.scalars().all()

    return {
        "id": user.id,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "email_verified": user.email_verified,
        "country_code": user.country_code,
        "phone_number": user.phone_number,
        "kyc_status": user.kyc_status,
        "expected_salary_day": user.expected_salary_day,
        "created_at": user.created_at,
        "salary_account": {
            "account_number": va.account_number,
            "account_name": va.account_name,
            "bank_name": va.bank_name,
            "status": va.status,
        } if va else None,
        "wallets": [
            {
                "id": w.id,
                "name": w.name,
                "category": w.category,
                "balance_kobo": w.cached_balance_kobo,
                "target_kobo": w.target_amount_kobo,
            }
            for w in wallets
        ],
        "beneficiaries": [
            {
                "id": b.id,
                "name": b.name,
                "bank_name": b.bank_name,
                "account_number_masked": "*" * 6 + b.account_number[-4:],
            }
            for b in beneficiaries
        ],
        "split_rules": [
            {
                "id": r.id,
                "name": r.name,
                "destination_type": r.destination_type,
                "allocation_method": r.allocation_method,
                "allocation_value": r.allocation_value,
                "priority": r.priority,
                "status": r.status,
            }
            for r in rules
        ],
        "recent_executions": [
            {
                "id": e.id,
                "trigger": e.trigger,
                "salary_amount_kobo": e.salary_amount_kobo,
                "status": e.status,
                "executed_at": e.executed_at,
            }
            for e in executions
        ],
    }


async def initiate_pay_in(
    db: AsyncSession,
    admin: Admin,
    data: PayInRequest,
) -> dict:
    """
    Initiate a test salary pay-in for a verified user.
    Uses the same provider flow as a real salary credit.
    """
    from app.modules.users.models import User, VirtualAccount

    # Verify user eligibility
    user_result = await db.execute(select(User).where(User.id == data.user_id))
    user = user_result.scalar_one_or_none()
    if user is None:
        raise NotFoundError("User")

    if user.kyc_status != KYCStatus.APPROVED:
        raise ForbiddenError()

    va_result = await db.execute(
        select(VirtualAccount).where(VirtualAccount.user_id == data.user_id)
    )
    va = va_result.scalar_one_or_none()
    if va is None or va.status != VirtualAccountStatus.ACTIVE:
        raise VirtualAccountRequiredError()

    # Record audit log before initiating
    db.add(AuditLog(
        admin_id=admin.id,
        action="admin_pay_in_initiated",
        resource_type="user",
        resource_id=data.user_id,
        detail=f"amount_kobo={data.amount_kobo}",
    ))
    await db.flush()

    # Use the payout provider to simulate a pay-in in sandbox mode
    from app.providers.provider_factory import get_virtual_account_provider
    from app.modules.split_engine.service import handle_salary_webhook
    import uuid

    provider_reference = f"admin-payin-{uuid.uuid4().hex[:12].upper()}"

    execution = await handle_salary_webhook(
        db=db,
        provider_reference=provider_reference,
        amount_kobo=data.amount_kobo,
        user_id=data.user_id,
        settled_at="",
        narration=f"Admin test pay-in by {admin.email}",
    )

    db.add(AuditLog(
        admin_id=admin.id,
        action="admin_pay_in_completed",
        resource_type="split_execution",
        resource_id=execution.id,
        detail=f"status={execution.status.value}",
    ))

    # Build rule breakdown
    from app.modules.split_engine.models import SplitRuleExecution
    rule_execs_result = await db.execute(
        select(SplitRuleExecution).where(
            SplitRuleExecution.split_execution_id == execution.id
        ).order_by(SplitRuleExecution.priority.asc())
    )
    rule_execs = rule_execs_result.scalars().all()

    return {
        "execution_id": execution.id,
        "user_id": data.user_id,
        "amount_kobo": data.amount_kobo,
        "status": execution.status,
        "total_allocated_kobo": execution.total_allocated_kobo,
        "total_transferred_kobo": execution.total_transferred_kobo,
        "remaining_kobo": execution.remaining_kobo,
        "executed_at": execution.executed_at,
        "provider_reference": provider_reference,
        "rule_breakdown": [
            {
                "rule_name": re.rule_name,
                "destination_name": re.destination_name,
                "destination_type": re.destination_type,
                "requested_amount_kobo": re.requested_amount_kobo,
                "actual_amount_kobo": re.actual_amount_kobo,
                "status": re.status,
                "failure_reason": re.failure_reason,
            }
            for re in rule_execs
        ],
    }


async def update_admin_profile(
    db: AsyncSession,
    admin: Admin,
    data: AdminProfileUpdateRequest,
) -> Admin:
    if data.first_name is not None:
        admin.first_name = data.first_name.strip()
    if data.last_name is not None:
        admin.last_name = data.last_name.strip()
    if data.phone_number is not None:
        admin.phone_number = data.phone_number.strip()

    db.add(AuditLog(
        admin_id=admin.id,
        action="admin_profile_updated",
        resource_type="admin",
        resource_id=admin.id,
    ))
    return admin
