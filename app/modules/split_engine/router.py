from fastapi import APIRouter, Depends

from app.core.dependencies import DBSession, EligibleUser, VerifiedUser
from app.core.pagination import PaginatedResponse, PaginationParams
from app.modules.split_engine import service
from app.modules.split_engine.schemas import (
    RunNowResponse,
    SplitExecutionResponse,
    SplitRuleExecutionResponse,
)

router = APIRouter(prefix="/splits", tags=["Split Execution"])


@router.get("/", response_model=PaginatedResponse[SplitExecutionResponse])
async def list_executions(
    db: DBSession,
    current_user: VerifiedUser,
    params: PaginationParams = Depends(),
):
    executions, total = await service.get_execution_history(
        db, current_user.id, page=params.page, page_size=params.page_size
    )
    items = []
    for ex in executions:
        rule_execs = await _load_rule_executions(db, ex.id)
        items.append(SplitExecutionResponse(
            id=ex.id,
            user_id=ex.user_id,
            trigger=ex.trigger,
            salary_amount_kobo=ex.salary_amount_kobo,
            total_allocated_kobo=ex.total_allocated_kobo,
            total_transferred_kobo=ex.total_transferred_kobo,
            remaining_kobo=ex.remaining_kobo,
            status=ex.status,
            executed_at=ex.executed_at,
            created_at=ex.created_at,
            rule_executions=rule_execs,
        ))
    return PaginatedResponse.build(items=items, total=total, params=params)


@router.get("/{execution_id}", response_model=SplitExecutionResponse)
async def get_execution(
    execution_id: str,
    db: DBSession,
    current_user: VerifiedUser,
):
    ex = await service.get_execution_detail(db, current_user.id, execution_id)
    rule_execs = await _load_rule_executions(db, ex.id)
    return SplitExecutionResponse(
        id=ex.id,
        user_id=ex.user_id,
        trigger=ex.trigger,
        salary_amount_kobo=ex.salary_amount_kobo,
        total_allocated_kobo=ex.total_allocated_kobo,
        total_transferred_kobo=ex.total_transferred_kobo,
        remaining_kobo=ex.remaining_kobo,
        status=ex.status,
        executed_at=ex.executed_at,
        created_at=ex.created_at,
        rule_executions=rule_execs,
    )


@router.post("/run-now", response_model=RunNowResponse)
async def run_now(
    db: DBSession,
    current_user: EligibleUser,
):
    """
    Manually trigger a split against eligible unallocated salary funds.
    Requires full eligibility (KYC approved + active salary account).
    The same salary funds cannot be split twice — idempotency is enforced.
    """
    ex = await service.run_now(db, current_user.id)
    rule_execs = await _load_rule_executions(db, ex.id)
    execution_response = SplitExecutionResponse(
        id=ex.id,
        user_id=ex.user_id,
        trigger=ex.trigger,
        salary_amount_kobo=ex.salary_amount_kobo,
        total_allocated_kobo=ex.total_allocated_kobo,
        total_transferred_kobo=ex.total_transferred_kobo,
        remaining_kobo=ex.remaining_kobo,
        status=ex.status,
        executed_at=ex.executed_at,
        created_at=ex.created_at,
        rule_executions=rule_execs,
    )
    return RunNowResponse(
        execution=execution_response,
        message=f"Split completed with status: {ex.status.value}",
    )


async def _load_rule_executions(
    db, execution_id: str
) -> list[SplitRuleExecutionResponse]:
    from sqlalchemy import select
    from app.modules.split_engine.models import SplitRuleExecution
    result = await db.execute(
        select(SplitRuleExecution)
        .where(SplitRuleExecution.split_execution_id == execution_id)
        .order_by(SplitRuleExecution.priority.asc())
    )
    rows = result.scalars().all()
    return [SplitRuleExecutionResponse.model_validate(r) for r in rows]
