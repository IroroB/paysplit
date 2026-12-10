from datetime import date, datetime

from pydantic import BaseModel, field_validator

from app.core.enums import KYCIdentifierType, KYCStatus, UserStatus, VirtualAccountStatus


class UserProfileResponse(BaseModel):
    id: str
    first_name: str
    last_name: str
    email: str
    email_verified: bool
    country_code: str | None
    phone_number: str | None
    expected_salary_day: int | None
    status: UserStatus
    kyc_status: KYCStatus
    created_at: datetime

    model_config = {"from_attributes": True}


class SetupProfileRequest(BaseModel):
    country_code: str
    phone_number: str

    @field_validator("country_code")
    @classmethod
    def validate_country_code(cls, v: str) -> str:
        v = v.strip().upper()
        if not (2 <= len(v) <= 3):
            raise ValueError("Country code must be 2 or 3 characters.")
        return v

    @field_validator("phone_number")
    @classmethod
    def validate_phone(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Phone number is required.")
        return v


class UpdateProfileRequest(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    phone_number: str | None = None
    country_code: str | None = None

    @field_validator("country_code")
    @classmethod
    def validate_country_code(cls, v: str | None) -> str | None:
        if v is not None:
            v = v.strip().upper()
            if not (2 <= len(v) <= 3):
                raise ValueError("Country code must be 2 or 3 characters.")
        return v


class KYCSubmitRequest(BaseModel):
    identifier_type: KYCIdentifierType
    identifier_value: str

    @field_validator("identifier_value")
    @classmethod
    def validate_identifier(cls, v: str) -> str:
        v = v.strip()
        if not v.isdigit() or len(v) != 11:
            raise ValueError("NIN and BVN must be exactly 11 digits.")
        return v


class KYCStatusResponse(BaseModel):
    kyc_status: KYCStatus
    identity_status: KYCStatus
    liveness_status: str
    failure_reason: str | None
    submitted_at: datetime | None

    model_config = {"from_attributes": True}


class LivenessInitResponse(BaseModel):
    session_id: str
    widget_url: str


class VirtualAccountResponse(BaseModel):
    account_number: str
    account_name: str
    bank_name: str
    bank_code: str
    status: VirtualAccountStatus

    model_config = {"from_attributes": True}


class ExpectedSalaryDateRequest(BaseModel):
    expected_salary_day: int

    @field_validator("expected_salary_day")
    @classmethod
    def validate_day(cls, v: int) -> int:
        if not (1 <= v <= 31):
            raise ValueError("Expected salary day must be between 1 and 31.")
        return v


class ExpectedSalaryDateResponse(BaseModel):
    expected_salary_day: int | None
    next_expected_date: date | None
