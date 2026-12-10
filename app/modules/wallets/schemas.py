from datetime import datetime

from pydantic import BaseModel, field_validator, model_validator

from app.core.enums import WalletCategory


class WalletCreateRequest(BaseModel):
    name: str
    category: WalletCategory
    description: str | None = None
    target_amount_kobo: int | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Wallet name is required.")
        if len(v) > 100:
            raise ValueError("Wallet name must be 100 characters or fewer.")
        return v

    @field_validator("description")
    @classmethod
    def validate_description(cls, v: str | None) -> str | None:
        if v is not None and len(v) > 500:
            raise ValueError("Description must be 500 characters or fewer.")
        return v

    @field_validator("target_amount_kobo")
    @classmethod
    def validate_target(cls, v: int | None) -> int | None:
        if v is not None and v <= 0:
            raise ValueError("Target amount must be greater than zero.")
        return v


class WalletUpdateRequest(BaseModel):
    name: str | None = None
    category: WalletCategory | None = None
    description: str | None = None
    # Explicitly pass null to clear the target
    target_amount_kobo: int | None = None
    clear_target: bool = False

    @field_validator("target_amount_kobo")
    @classmethod
    def validate_target(cls, v: int | None) -> int | None:
        if v is not None and v <= 0:
            raise ValueError("Target amount must be greater than zero.")
        return v


class WalletResponse(BaseModel):
    id: str
    name: str
    category: WalletCategory
    description: str | None
    target_amount_kobo: int | None
    cached_balance_kobo: int
    target_progress_percent: float | None = None
    is_active: bool
    created_at: datetime
    has_split_rule: bool = False

    model_config = {"from_attributes": True}

    @classmethod
    def from_wallet(cls, wallet, has_rule: bool = False) -> "WalletResponse":
        progress = None
        if wallet.target_amount_kobo and wallet.target_amount_kobo > 0:
            progress = round(
                (wallet.cached_balance_kobo / wallet.target_amount_kobo) * 100, 2
            )
        return cls(
            id=wallet.id,
            name=wallet.name,
            category=wallet.category,
            description=wallet.description,
            target_amount_kobo=wallet.target_amount_kobo,
            cached_balance_kobo=wallet.cached_balance_kobo,
            target_progress_percent=progress,
            is_active=wallet.is_active,
            created_at=wallet.created_at,
            has_split_rule=has_rule,
        )


class WalletDetailResponse(WalletResponse):
    total_allocated_kobo: int = 0
    total_moved_to_salary_kobo: int = 0


class MoveToSalaryRequest(BaseModel):
    amount_kobo: int

    @field_validator("amount_kobo")
    @classmethod
    def validate_amount(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("Amount must be greater than zero.")
        return v
