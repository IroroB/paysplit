"""Unit tests for JWT and password security utilities."""
import pytest
from jose import JWTError

from app.core.security import (
    TOKEN_TYPE_ACCESS,
    TOKEN_TYPE_ADMIN_ACCESS,
    TOKEN_TYPE_EMAIL_VERIFY,
    TOKEN_TYPE_PASSWORD_RESET,
    TOKEN_TYPE_REFRESH,
    create_access_token,
    create_admin_access_token,
    create_email_verification_token,
    create_password_reset_token,
    create_refresh_token,
    decode_token,
    hash_password,
    validate_password_strength,
    validate_token_type,
    verify_password,
)
from app.config import get_settings
from app.core.exceptions import InvalidTokenError

settings = get_settings()


class TestPasswordHashing:
    def test_hash_is_not_plaintext(self):
        hashed = hash_password("Password1")
        assert hashed != "Password1"

    def test_correct_password_verifies(self):
        hashed = hash_password("Password1")
        assert verify_password("Password1", hashed) is True

    def test_wrong_password_fails(self):
        hashed = hash_password("Password1")
        assert verify_password("WrongPass1", hashed) is False


class TestPasswordStrength:
    def test_valid_password_returns_no_errors(self):
        assert validate_password_strength("StrongPass1") == []

    def test_too_short_returns_error(self):
        errors = validate_password_strength("Abc1")
        assert any("8 characters" in e for e in errors)

    def test_no_uppercase_returns_error(self):
        errors = validate_password_strength("password1")
        assert any("uppercase" in e for e in errors)

    def test_no_lowercase_returns_error(self):
        errors = validate_password_strength("PASSWORD1")
        assert any("lowercase" in e for e in errors)

    def test_no_digit_returns_error(self):
        errors = validate_password_strength("PasswordNoDigit")
        assert any("number" in e for e in errors)


class TestTokenCreation:
    def test_access_token_has_correct_type(self):
        token = create_access_token("user-123")
        payload = decode_token(token)
        assert payload["type"] == TOKEN_TYPE_ACCESS
        assert payload["sub"] == "user-123"

    def test_refresh_token_has_correct_type(self):
        token = create_refresh_token("user-123")
        payload = decode_token(token)
        assert payload["type"] == TOKEN_TYPE_REFRESH

    def test_email_verify_token_has_correct_type(self):
        token = create_email_verification_token("user-123")
        payload = decode_token(token)
        assert payload["type"] == TOKEN_TYPE_EMAIL_VERIFY

    def test_password_reset_token_has_correct_type(self):
        token = create_password_reset_token("user-123")
        payload = decode_token(token)
        assert payload["type"] == TOKEN_TYPE_PASSWORD_RESET

    def test_admin_token_uses_admin_secret(self):
        token = create_admin_access_token("admin-123")
        # Should decode with admin secret
        payload = decode_token(token, secret=settings.admin_secret_key)
        assert payload["type"] == TOKEN_TYPE_ADMIN_ACCESS
        assert payload["scope"] == "admin"

    def test_admin_token_fails_with_user_secret(self):
        token = create_admin_access_token("admin-123")
        with pytest.raises(JWTError):
            decode_token(token, secret=settings.secret_key)

    def test_user_token_fails_with_admin_secret(self):
        token = create_access_token("user-123")
        with pytest.raises(JWTError):
            decode_token(token, secret=settings.admin_secret_key)


class TestTokenValidation:
    def test_validate_correct_type_passes(self):
        token = create_access_token("user-123")
        payload = decode_token(token)
        # Should not raise
        validate_token_type(payload, TOKEN_TYPE_ACCESS)

    def test_validate_wrong_type_raises(self):
        token = create_access_token("user-123")
        payload = decode_token(token)
        with pytest.raises(InvalidTokenError):
            validate_token_type(payload, TOKEN_TYPE_REFRESH)
