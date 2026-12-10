from datetime import datetime

from pydantic import BaseModel, field_validator

from app.core.enums import BeneficiaryCategory


class BeneficiaryCreateRequest(BaseModel):
    name: str
    category: BeneficiaryCategory
    bank_name: str
    bank_code: str
    account_number: str
    narration: str | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Beneficiary name is required.")
        if len(v) > 150:
            raise ValueError("Name must be 150 characters or fewer.")
        return v

    @field_validator("account_number")
    @classmethod
    def validate_account_number(cls, v: str) -> str:
        v = v.strip()
        if not v.isdigit() or len(v) != 10:
            raise ValueError("Account number must be exactly 10 digits.")
        return v

    @field_validator("bank_code")
    @classmethod
    def validate_bank_code(cls, v: str) -> str:
        return v.strip()

    @field_validator("narration")
    @classmethod
    def validate_narration(cls, v: str | None) -> str | None:
        if v is not None and len(v) > 255:
            raise ValueError("Narration must be 255 characters or fewer.")
        return v


class BeneficiaryUpdateRequest(BaseModel):
    name: str | None = None
    category: BeneficiaryCategory | None = None
    narration: str | None = None


class BeneficiaryResponse(BaseModel):
    id: str
    name: str
    category: BeneficiaryCategory
    bank_name: str
    bank_code: str
    account_number_masked: str
    account_name: str | None
    narration: str | None
    is_active: bool
    has_split_rule: bool = False
    created_at: datetime

    model_config = {"from_attributes": True}

    @classmethod
    def from_beneficiary(
        cls, beneficiary, has_rule: bool = False
    ) -> "BeneficiaryResponse":
        # Mask all but last 4 digits
        acct = beneficiary.account_number
        masked = "*" * (len(acct) - 4) + acct[-4:]
        return cls(
            id=beneficiary.id,
            name=beneficiary.name,
            category=beneficiary.category,
            bank_name=beneficiary.bank_name,
            bank_code=beneficiary.bank_code,
            account_number_masked=masked,
            account_name=beneficiary.account_name,
            narration=beneficiary.narration,
            is_active=beneficiary.is_active,
            has_split_rule=has_rule,
            created_at=beneficiary.created_at,
        )


class AccountLookupRequest(BaseModel):
    account_number: str
    bank_code: str

    @field_validator("account_number")
    @classmethod
    def validate_account_number(cls, v: str) -> str:
        v = v.strip()
        if not v.isdigit() or len(v) != 10:
            raise ValueError("Account number must be exactly 10 digits.")
        return v


class AccountLookupResponse(BaseModel):
    account_number: str
    account_name: str
    bank_code: str


class BankResponse(BaseModel):
    name: str
    code: str
