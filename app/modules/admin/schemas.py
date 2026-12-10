from datetime import datetime

from pydantic import BaseModel, EmailStr, field_validator

from app.core.enums import AdminRole, KYCStatus, SplitExecutionStatus, VirtualAccountStatus
from app.core.security import validate_password_strength


class AdminLoginRequest(BaseModel):
    email: EmailStr
    password: str


class AdminTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class AdminForgotPasswordRequest(BaseModel):
    email: EmailStr


class AdminResetPasswordRequest(BaseModel):
    token: str
    password: str
    confirm_password: str

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        errors = validate_password_strength(v)
        if errors:
            raise ValueError(" ".join(errors))
        return v


class AdminProfileUpdateRequest(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    phone_number: str | None = None


class AdminChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str
    confirm_password: str

    @field_validator("new_password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        errors = validate_password_strength(v)
        if errors:
            raise ValueError(" ".join(errors))
        return v


class AdminProfileResponse(BaseModel):
    id: str
    first_name: str
    last_name: str
    email: str
    phone_number: str | None
    role: AdminRole
    created_at: datetime

    model_config = {"from_attributes": True}


class AdminUserListItem(BaseModel):
    id: str
    first_name: str
    last_name: str
    email: str
    email_verified: bool
    kyc_status: KYCStatus
    has_salary_account: bool
    salary_account_status: VirtualAccountStatus | None
    created_at: datetime
    eligible_for_pay_in: bool  # True only if KYC approved + active salary account


class AdminUserDetailResponse(BaseModel):
    id: str
    first_name: str
    last_name: str
    email: str
    email_verified: bool
    country_code: str | None
    phone_number: str | None
    kyc_status: KYCStatus
    expected_salary_day: int | None
    created_at: datetime

    salary_account: dict | None = None
    wallets: list[dict] = []
    beneficiaries: list[dict] = []
    split_rules: list[dict] = []
    recent_executions: list[dict] = []


class AdminStatsResponse(BaseModel):
    total_users: int
    verified_users: int
    unverified_users: int
    total_salary_paid_kobo: int


class PayInRequest(BaseModel):
    user_id: str
    amount_kobo: int

    @field_validator("amount_kobo")
    @classmethod
    def validate_amount(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("Amount must be greater than zero.")
        if v < 100:
            raise ValueError("Minimum pay-in amount is ₦1.00 (100 kobo).")
        return v


class PayInResultResponse(BaseModel):
    execution_id: str
    user_id: str
    amount_kobo: int
    status: SplitExecutionStatus
    total_allocated_kobo: int
    total_transferred_kobo: int
    remaining_kobo: int
    executed_at: datetime | None
    rule_breakdown: list[dict] = []
    provider_reference: str | None = None


class MessageResponse(BaseModel):
    message: str
