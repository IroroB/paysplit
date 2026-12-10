from datetime import datetime

from pydantic import BaseModel, field_validator, model_validator

from app.core.enums import AllocationMethod, DestinationType, SplitRuleStatus


class SplitRuleCreateRequest(BaseModel):
    name: str
    destination_type: DestinationType
    destination_id: str
    allocation_method: AllocationMethod
    allocation_value: int
    priority: int

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Rule name is required.")
        if len(v) > 150:
            raise ValueError("Rule name must be 150 characters or fewer.")
        return v

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, v: int) -> int:
        if not (1 <= v <= 10):
            raise ValueError("Priority must be between 1 and 10.")
        return v

    @model_validator(mode="after")
    def validate_allocation_value(self) -> "SplitRuleCreateRequest":
        if self.allocation_method == AllocationMethod.FIXED:
            if self.allocation_value <= 0:
                raise ValueError("Fixed amount must be greater than zero.")
        elif self.allocation_method == AllocationMethod.PERCENTAGE:
            # Stored as basis points: 100 = 1%, 10000 = 100%
            if not (1 <= self.allocation_value <= 10000):
                raise ValueError(
                    "Percentage must be between 0.01% (1 basis point) "
                    "and 100% (10000 basis points)."
                )
        return self


class SplitRuleUpdateRequest(BaseModel):
    name: str | None = None
    allocation_method: AllocationMethod | None = None
    allocation_value: int | None = None
    priority: int | None = None
    status: SplitRuleStatus | None = None

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, v: int | None) -> int | None:
        if v is not None and not (1 <= v <= 10):
            raise ValueError("Priority must be between 1 and 10.")
        return v


class SplitRuleResponse(BaseModel):
    id: str
    name: str
    destination_type: DestinationType
    destination_id: str
    destination_name: str
    allocation_method: AllocationMethod
    allocation_value: int
    allocation_display: str
    priority: int
    status: SplitRuleStatus
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}

    @classmethod
    def from_rule(cls, rule, destination_name: str = "") -> "SplitRuleResponse":
        if rule.allocation_method == AllocationMethod.FIXED:
            # Format as naira from kobo
            naira = rule.allocation_value / 100
            display = f"₦{naira:,.2f}"
        else:
            percent = rule.allocation_value / 100
            display = f"{percent:.2f}%"

        return cls(
            id=rule.id,
            name=rule.name,
            destination_type=rule.destination_type,
            destination_id=rule.destination_id,
            destination_name=destination_name,
            allocation_method=rule.allocation_method,
            allocation_value=rule.allocation_value,
            allocation_display=display,
            priority=rule.priority,
            status=rule.status,
            created_at=rule.created_at,
            updated_at=rule.updated_at,
        )
