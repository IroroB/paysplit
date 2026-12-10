from datetime import UTC, datetime, timedelta
from typing import Any

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.config import get_settings

settings = get_settings()

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

ALGORITHM = "HS256"

TOKEN_TYPE_ACCESS = "access"
TOKEN_TYPE_REFRESH = "refresh"
TOKEN_TYPE_EMAIL_VERIFY = "email_verify"
TOKEN_TYPE_PASSWORD_RESET = "password_reset"
TOKEN_TYPE_ADMIN_ACCESS = "admin_access"
TOKEN_TYPE_ADMIN_RESET = "admin_reset"


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def _create_token(
    subject: str,
    token_type: str,
    secret: str,
    expires_delta: timedelta,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "iat": now,
        "exp": now + expires_delta,
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, secret, algorithm=ALGORITHM)


def create_access_token(user_id: str) -> str:
    return _create_token(
        subject=user_id,
        token_type=TOKEN_TYPE_ACCESS,
        secret=settings.secret_key,
        expires_delta=timedelta(minutes=settings.access_token_expire_minutes),
    )


def create_refresh_token(user_id: str) -> str:
    return _create_token(
        subject=user_id,
        token_type=TOKEN_TYPE_REFRESH,
        secret=settings.secret_key,
        expires_delta=timedelta(days=settings.refresh_token_expire_days),
    )


def create_email_verification_token(user_id: str) -> str:
    return _create_token(
        subject=user_id,
        token_type=TOKEN_TYPE_EMAIL_VERIFY,
        secret=settings.secret_key,
        expires_delta=timedelta(hours=24),
    )


def create_password_reset_token(user_id: str) -> str:
    return _create_token(
        subject=user_id,
        token_type=TOKEN_TYPE_PASSWORD_RESET,
        secret=settings.secret_key,
        expires_delta=timedelta(hours=1),
    )


def create_admin_access_token(admin_id: str) -> str:
    return _create_token(
        subject=admin_id,
        token_type=TOKEN_TYPE_ADMIN_ACCESS,
        secret=settings.admin_secret_key,
        expires_delta=timedelta(minutes=settings.access_token_expire_minutes),
        extra_claims={"scope": "admin"},
    )


def create_admin_reset_token(admin_id: str) -> str:
    return _create_token(
        subject=admin_id,
        token_type=TOKEN_TYPE_ADMIN_RESET,
        secret=settings.admin_secret_key,
        expires_delta=timedelta(hours=1),
    )


def decode_token(
    token: str,
    secret: str | None = None,
) -> dict[str, Any]:
    """Decode and return the token payload. Raises JWTError on any failure."""
    _secret = secret if secret is not None else settings.secret_key
    return jwt.decode(token, _secret, algorithms=[ALGORITHM])


def validate_token_type(payload: dict[str, Any], expected_type: str) -> None:
    from app.core.exceptions import InvalidTokenError
    if payload.get("type") != expected_type:
        raise InvalidTokenError()


def validate_password_strength(password: str) -> list[str]:
    """Return a list of unmet password requirements (empty list means valid)."""
    errors: list[str] = []
    if len(password) < 8:
        errors.append("Password must be at least 8 characters.")
    if not any(c.isupper() for c in password):
        errors.append("Password must contain at least one uppercase letter.")
    if not any(c.islower() for c in password):
        errors.append("Password must contain at least one lowercase letter.")
    if not any(c.isdigit() for c in password):
        errors.append("Password must contain at least one number.")
    return errors
