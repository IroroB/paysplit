from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import KYCStatus, VirtualAccountStatus
from app.core.exceptions import (
    EmailNotVerifiedError,
    ForbiddenError,
    InvalidTokenError,
    KYCRequiredError,
    VirtualAccountRequiredError,
)
from app.core.security import (
    TOKEN_TYPE_ACCESS,
    TOKEN_TYPE_ADMIN_ACCESS,
    decode_token,
    validate_token_type,
)
from app.database import get_db

bearer_scheme = HTTPBearer()


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Validate the bearer token and return the authenticated User."""
    from sqlalchemy import select
    from app.modules.users.models import User

    try:
        payload = decode_token(credentials.credentials)
        validate_token_type(payload, TOKEN_TYPE_ACCESS)
        user_id: str | None = payload.get("sub")
        if not user_id:
            raise InvalidTokenError()
    except JWTError:
        raise InvalidTokenError()

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise InvalidTokenError()
    return user


async def get_current_verified_user(
    current_user=Depends(get_current_user),
):
    """Require email verification."""
    if not current_user.email_verified:
        raise EmailNotVerifiedError()
    return current_user


async def get_current_kyc_approved_user(
    current_user=Depends(get_current_verified_user),
):
    """
    Require KYC approval.
    Gate for all restricted financial actions — enforced on the backend
    regardless of what the client sends.
    """
    if current_user.kyc_status != KYCStatus.APPROVED:
        raise KYCRequiredError()
    return current_user


async def get_current_eligible_user(
    current_user=Depends(get_current_kyc_approved_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Require KYC approval AND an active virtual salary account.
    Used for split execution and money-movement routes.
    """
    from sqlalchemy import select
    from app.modules.users.models import VirtualAccount

    result = await db.execute(
        select(VirtualAccount).where(VirtualAccount.user_id == current_user.id)
    )
    va = result.scalar_one_or_none()

    if va is None or va.status != VirtualAccountStatus.ACTIVE:
        raise VirtualAccountRequiredError()
    return current_user


async def get_current_admin(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Validate the admin bearer token and return the authenticated Admin."""
    from sqlalchemy import select
    from app.modules.admin.models import Admin
    from app.config import get_settings

    settings = get_settings()

    try:
        payload = decode_token(credentials.credentials, secret=settings.admin_secret_key)
        validate_token_type(payload, TOKEN_TYPE_ADMIN_ACCESS)
        if payload.get("scope") != "admin":
            raise ForbiddenError()
        admin_id: str | None = payload.get("sub")
        if not admin_id:
            raise InvalidTokenError()
    except JWTError:
        raise InvalidTokenError()

    result = await db.execute(select(Admin).where(Admin.id == admin_id))
    admin = result.scalar_one_or_none()
    if admin is None or not admin.is_active:
        raise InvalidTokenError()
    return admin


# ── Convenience type aliases ──────────────────────────────────

DBSession = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[object, Depends(get_current_user)]
VerifiedUser = Annotated[object, Depends(get_current_verified_user)]
KYCApprovedUser = Annotated[object, Depends(get_current_kyc_approved_user)]
EligibleUser = Annotated[object, Depends(get_current_eligible_user)]
CurrentAdmin = Annotated[object, Depends(get_current_admin)]
