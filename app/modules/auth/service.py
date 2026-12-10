import json
from datetime import UTC, datetime

import structlog
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.exceptions import (
    DuplicateEmailError,
    EmailNotVerifiedError,
    InvalidCredentialsError,
    InvalidTokenError,
    RateLimitError,
)
from app.core.security import (
    TOKEN_TYPE_EMAIL_VERIFY,
    TOKEN_TYPE_PASSWORD_RESET,
    TOKEN_TYPE_REFRESH,
    create_access_token,
    create_email_verification_token,
    create_password_reset_token,
    create_refresh_token,
    decode_token,
    hash_password,
    validate_token_type,
    verify_password,
)
from app.modules.admin.models import AuditLog
from app.modules.auth.schemas import RegisterRequest
from app.modules.users.models import KYCRecord, User

logger = structlog.get_logger(__name__)
settings = get_settings()


async def register(
    db: AsyncSession,
    data: RegisterRequest,
    redis=None,
) -> User:
    # Check for duplicate email
    result = await db.execute(select(User).where(User.email == data.email.lower()))
    if result.scalar_one_or_none():
        raise DuplicateEmailError()

    user = User(
        first_name=data.first_name.strip(),
        last_name=data.last_name.strip(),
        email=data.email.lower(),
        hashed_password=hash_password(data.password),
    )
    db.add(user)
    await db.flush()  # Get the user.id before creating related records

    # Create the KYC record shell
    kyc = KYCRecord(user_id=user.id)
    db.add(kyc)

    # Audit log
    db.add(AuditLog(
        user_id=user.id,
        action="user_registered",
        resource_type="user",
        resource_id=user.id,
    ))

    await db.flush()

    # Send verification email (non-blocking — failure must not break registration)
    token = create_email_verification_token(user.id)
    verify_link = f"{settings.frontend_url}/verify-email?token={token}"
    try:
        from app.modules.notifications.service import send_verification_email
        await send_verification_email(user.email, user.first_name, verify_link)
    except Exception as exc:
        logger.warning("Failed to send verification email", user_id=user.id, error=str(exc))

    logger.info("User registered", user_id=user.id, email=user.email)
    return user


async def verify_email(db: AsyncSession, token: str) -> User:
    try:
        payload = decode_token(token)
        validate_token_type(payload, TOKEN_TYPE_EMAIL_VERIFY)
        user_id: str = payload.get("sub", "")
    except JWTError:
        raise InvalidTokenError()

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise InvalidTokenError()

    if user.email_verified:
        # Idempotent — already verified is fine
        return user

    user.email_verified = True
    db.add(AuditLog(
        user_id=user.id,
        action="email_verified",
        resource_type="user",
        resource_id=user.id,
    ))

    logger.info("Email verified", user_id=user.id)
    return user


async def login(
    db: AsyncSession,
    email: str,
    password: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[str, str]:
    result = await db.execute(select(User).where(User.email == email.lower()))
    user = result.scalar_one_or_none()

    # Same error whether email missing or password wrong — prevents user enumeration
    if user is None or not verify_password(password, user.hashed_password):
        raise InvalidCredentialsError()

    if not user.email_verified:
        raise EmailNotVerifiedError()

    access_token = create_access_token(user.id)
    refresh_token = create_refresh_token(user.id)

    db.add(AuditLog(
        user_id=user.id,
        action="user_login",
        resource_type="user",
        resource_id=user.id,
        ip_address=ip_address,
        user_agent=user_agent,
    ))

    logger.info("User logged in", user_id=user.id)
    return access_token, refresh_token


async def refresh_tokens(db: AsyncSession, refresh_token: str) -> tuple[str, str]:
    try:
        payload = decode_token(refresh_token)
        validate_token_type(payload, TOKEN_TYPE_REFRESH)
        user_id: str = payload.get("sub", "")
    except JWTError:
        raise InvalidTokenError()

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise InvalidTokenError()

    return create_access_token(user.id), create_refresh_token(user.id)


async def resend_verification(db: AsyncSession, redis, email: str) -> None:
    rate_key = f"resend_verify:{email.lower()}"
    if await redis.get(rate_key):
        raise RateLimitError()
    await redis.setex(rate_key, 60, "1")

    result = await db.execute(select(User).where(User.email == email.lower()))
    user = result.scalar_one_or_none()

    # Return silently regardless — prevents email enumeration
    if user is None or user.email_verified:
        return

    token = create_email_verification_token(user.id)
    verify_link = f"{settings.frontend_url}/verify-email?token={token}"

    try:
        from app.modules.notifications.service import send_verification_email
        await send_verification_email(user.email, user.first_name, verify_link)
    except Exception as exc:
        logger.warning("Failed to resend verification email", user_id=user.id, error=str(exc))


async def forgot_password(db: AsyncSession, redis, email: str) -> None:
    rate_key = f"forgot_pw:{email.lower()}"
    if await redis.get(rate_key):
        raise RateLimitError()
    await redis.setex(rate_key, 60, "1")

    result = await db.execute(select(User).where(User.email == email.lower()))
    user = result.scalar_one_or_none()

    # Return silently regardless
    if user is None:
        return

    token = create_password_reset_token(user.id)
    reset_link = f"{settings.frontend_url}/reset-password?token={token}"

    try:
        from app.modules.notifications.service import send_password_reset_email
        await send_password_reset_email(user.email, user.first_name, reset_link)
    except Exception as exc:
        logger.warning("Failed to send password reset email", user_id=user.id, error=str(exc))


async def reset_password(db: AsyncSession, redis, token: str, new_password: str) -> None:
    # Check the token hasn't already been used
    used_key = f"used_token:{token}"
    if await redis.get(used_key):
        raise InvalidTokenError()

    try:
        payload = decode_token(token)
        validate_token_type(payload, TOKEN_TYPE_PASSWORD_RESET)
        user_id: str = payload.get("sub", "")
    except JWTError:
        raise InvalidTokenError()

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise InvalidTokenError()

    # Burn the token immediately
    await redis.setex(used_key, 7200, "1")  # 2-hour window matches token expiry

    user.hashed_password = hash_password(new_password)
    db.add(AuditLog(
        user_id=user.id,
        action="password_reset",
        resource_type="user",
        resource_id=user.id,
    ))

    logger.info("Password reset", user_id=user.id)
