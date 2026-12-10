from fastapi import APIRouter, Query

from app.core.dependencies import DBSession, EligibleUser, VerifiedUser
from app.core.enums import SplitRuleStatus
from app.modules.split_rules import service
from app.modules.split_rules.schemas import (
    SplitRuleCreateRequest,
    SplitRuleResponse,
    SplitRuleUpdateRequest,
)

router = APIRouter(prefix="/split-rules", tags=["Split Rules"])


@router.get("/", response_model=list[SplitRuleResponse])
async def list_rules(
    db: DBSession,
    current_user: VerifiedUser,
    status: SplitRuleStatus | None = Query(default=None),
):
    rules = await service.list_rules(db, current_user.id, status_filter=status)
    result = []
    for rule in rules:
        name = await service.resolve_destination_name(
            db, rule.destination_type, rule.destination_id
        )
        result.append(SplitRuleResponse.from_rule(rule, destination_name=name))
    return result


@router.post("/", response_model=SplitRuleResponse, status_code=201)
async def create_rule(
    data: SplitRuleCreateRequest,
    db: DBSession,
    current_user: VerifiedUser,
):
    rule = await service.create_rule(db, current_user.id, data)
    name = await service.resolve_destination_name(
        db, rule.destination_type, rule.destination_id
    )
    return SplitRuleResponse.from_rule(rule, destination_name=name)


@router.get("/{rule_id}", response_model=SplitRuleResponse)
async def get_rule(rule_id: str, db: DBSession, current_user: VerifiedUser):
    rule = await service.get_rule(db, current_user.id, rule_id)
    name = await service.resolve_destination_name(
        db, rule.destination_type, rule.destination_id
    )
    return SplitRuleResponse.from_rule(rule, destination_name=name)


@router.patch("/{rule_id}", response_model=SplitRuleResponse)
async def update_rule(
    rule_id: str,
    data: SplitRuleUpdateRequest,
    db: DBSession,
    current_user: VerifiedUser,
):
    rule = await service.update_rule(db, current_user.id, rule_id, data)
    name = await service.resolve_destination_name(
        db, rule.destination_type, rule.destination_id
    )
    return SplitRuleResponse.from_rule(rule, destination_name=name)


@router.post("/{rule_id}/activate", response_model=SplitRuleResponse)
async def activate_rule(
    rule_id: str,
    db: DBSession,
    current_user: EligibleUser,
):
    """Activation is a financial gate — requires KYC approval and active salary account."""
    rule = await service.activate_rule(db, current_user.id, rule_id)
    name = await service.resolve_destination_name(
        db, rule.destination_type, rule.destination_id
    )
    return SplitRuleResponse.from_rule(rule, destination_name=name)


@router.post("/{rule_id}/pause", response_model=SplitRuleResponse)
async def pause_rule(
    rule_id: str,
    db: DBSession,
    current_user: VerifiedUser,
):
    rule = await service.pause_rule(db, current_user.id, rule_id)
    name = await service.resolve_destination_name(
        db, rule.destination_type, rule.destination_id
    )
    return SplitRuleResponse.from_rule(rule, destination_name=name)


@router.post("/{rule_id}/resume", response_model=SplitRuleResponse)
async def resume_rule(
    rule_id: str,
    db: DBSession,
    current_user: EligibleUser,
):
    rule = await service.resume_rule(db, current_user.id, rule_id)
    name = await service.resolve_destination_name(
        db, rule.destination_type, rule.destination_id
    )
    return SplitRuleResponse.from_rule(rule, destination_name=name)


@router.delete("/{rule_id}", status_code=204)
async def delete_rule(
    rule_id: str,
    db: DBSession,
    current_user: VerifiedUser,
):
    await service.delete_rule(db, current_user.id, rule_id)
