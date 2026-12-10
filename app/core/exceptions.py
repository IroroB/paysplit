from fastapi import HTTPException, status

# HTTP 422 was renamed in newer Starlette — support both
if hasattr(status, "HTTP_422_UNPROCESSABLE_CONTENT"):
    HTTP_422 = status.HTTP_422_UNPROCESSABLE_CONTENT
else:
    HTTP_422 = status.HTTP_422_UNPROCESSABLE_ENTITY


class PaySplitException(HTTPException):
    """Base for all PaySplit domain errors."""

    def __init__(self, status_code: int, detail: str, error_code: str = "PAYSPLIT_ERROR"):
        super().__init__(status_code=status_code, detail=detail)
        self.error_code = error_code


# ── Auth ──────────────────────────────────────────────────────

class InvalidCredentialsError(PaySplitException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            error_code="INVALID_CREDENTIALS",
        )


class EmailNotVerifiedError(PaySplitException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email address has not been verified. Please check your inbox.",
            error_code="EMAIL_NOT_VERIFIED",
        )


class TokenExpiredError(PaySplitException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired.",
            error_code="TOKEN_EXPIRED",
        )


class InvalidTokenError(PaySplitException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
            error_code="INVALID_TOKEN",
        )


class DuplicateEmailError(PaySplitException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
            error_code="DUPLICATE_EMAIL",
        )


# ── Eligibility ───────────────────────────────────────────────

class KYCRequiredError(PaySplitException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Identity verification must be completed before this action is allowed.",
            error_code="KYC_REQUIRED",
        )


class KYCPendingError(PaySplitException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Identity verification is under review. Please wait for approval.",
            error_code="KYC_PENDING",
        )


class VirtualAccountRequiredError(PaySplitException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A provisioned salary account is required for this action.",
            error_code="VIRTUAL_ACCOUNT_REQUIRED",
        )


# ── Resources ─────────────────────────────────────────────────

class NotFoundError(PaySplitException):
    def __init__(self, resource: str = "Resource"):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{resource} not found.",
            error_code="NOT_FOUND",
        )


class ForbiddenError(PaySplitException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to perform this action.",
            error_code="FORBIDDEN",
        )


# ── Business rules ────────────────────────────────────────────

class DuplicateRuleError(PaySplitException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="This destination already has a split rule. Edit the existing rule instead.",
            error_code="DUPLICATE_RULE",
        )


class InsufficientFundsError(PaySplitException):
    def __init__(self):
        super().__init__(
            status_code=HTTP_422,
            detail="Insufficient funds to complete this action.",
            error_code="INSUFFICIENT_FUNDS",
        )


class DuplicateExecutionError(PaySplitException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="This salary payment has already been split.",
            error_code="DUPLICATE_EXECUTION",
        )


class WalletNonZeroBalanceError(PaySplitException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="A wallet with a non-zero balance cannot be deleted. Move funds to your salary account first.",
            error_code="WALLET_NON_ZERO_BALANCE",
        )


class WalletPendingTransactionsError(PaySplitException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="This wallet has pending transactions. Please wait for them to settle.",
            error_code="WALLET_PENDING_TRANSACTIONS",
        )


class ProviderError(PaySplitException):
    def __init__(self, detail: str = "An error occurred with the payment provider."):
        super().__init__(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=detail,
            error_code="PROVIDER_ERROR",
        )


class RateLimitError(PaySplitException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please wait before trying again.",
            error_code="RATE_LIMITED",
        )


class NoEligibleFundsError(PaySplitException):
    def __init__(self):
        super().__init__(
            status_code=HTTP_422,
            detail="No eligible unallocated salary funds are available to split.",
            error_code="NO_ELIGIBLE_FUNDS",
        )
