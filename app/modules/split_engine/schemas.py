from datetime import datetime

from pydantic import BaseModel

from app.core.enums import (
    AllocationMethod,
    DestinationType,
    SplitExecutionStatus,
    SplitRuleExecutionStatus,
)


class SplitRuleExecutionResponse(BaseModel):
    id: str
    rule_name: str
    destination_type: DestinationType
    destination_id: str
    destination_name: str
    priority: int
    allocation_method: AllocationMethod
    allocation_value: int
    requested_amount_kobo: int
    actual_amount_kobo: int
    available_at_execution_kobo: int
    status: SplitRuleExecutionStatus
    failure_reason: str | None

    model_config = {"from_attributes": True}


class SplitExecutionResponse(BaseModel):
    id: str
    user_id: str
    trigger: str
    salary_amount_kobo: int
    total_allocated_kobo: int
    total_transferred_kobo: int
    remaining_kobo: int
    status: SplitExecutionStatus
    executed_at: datetime | None
    created_at: datetime
    rule_executions: list[SplitRuleExecutionResponse] = []

    model_config = {"from_attributes": True}


class RunNowResponse(BaseModel):
    execution: SplitExecutionResponse
    message: str
