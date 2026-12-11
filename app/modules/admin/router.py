from fastapi import APIRouter, Depends, Query, Request

from app.config import get_settings
from app.core.dependencies import CurrentAdmin, DBSession
from app.modules.admin import service
from app.modules.admin.models import Admin
from app.modules.admin.schemas import (
    AdminForgotPasswordRequest,
    AdminLoginRequest,
    AdminProfileResponse,
    AdminProfileUpdateRequest,
    AdminResetPasswordRequest,
    AdminStatsResponse,
    AdminTokenResponse,
    AdminUserDetailResponse,
    AdminUserListItem,
    MessageResponse,
    PayInRequest,
    PayInResultResponse,
)
from app.core.pagination import PaginatedResponse, PaginationParams
from app.redis_client import get_redis

router = APIRouter(prefix="/admin", tags=["Admin"])
settings = get_settings()


# ── Auth ──────────────────────────────────────────────────────

@router.post("/auth/login", response_model=AdminTokenResponse)
async def admin_login(
    data: AdminLoginRequest,
    request: Request,
    db: DBSession,
):
    token = await service.admin_login(
        db, data,
        ip_address=request.client.host if request.client else None,
    )
    return AdminTokenResponse(
        access_token=token,
        expires_in=settings.access_token_expire_minutes * 60,
    )


@router.post("/auth/forgot-password", response_model=MessageResponse)
async def admin_forgot_password(
    data: AdminForgotPasswordRequest,
    db: DBSession,
    redis=Depends(get_redis),
):
    await service.admin_forgot_password(db, redis, data.email)
    return {"message": "If that admin email is registered, a reset link has been sent."}


@router.post("/auth/reset-password", response_model=MessageResponse)
async def admin_reset_password(
    data: AdminResetPasswordRequest,
    db: DBSession,
    redis=Depends(get_redis),
):
    await service.admin_reset_password(db, redis, data.token, data.password)
    return {"message": "Password reset successfully."}


# ── Dashboard stats ───────────────────────────────────────────

@router.get("/stats", response_model=AdminStatsResponse)
async def get_stats(db: DBSession, _admin: CurrentAdmin):
    stats = await service.get_platform_stats(db)
    return AdminStatsResponse(**stats)


# ── Users ─────────────────────────────────────────────────────

@router.get("/users", response_model=PaginatedResponse[AdminUserListItem])
async def list_users(
    db: DBSession,
    _admin: CurrentAdmin,
    params: PaginationParams = Depends(),
    search: str | None = Query(default=None),
):
    users, total = await service.list_users(db, search=search, page=params.page, page_size=params.page_size)
    items = [AdminUserListItem(**u) for u in users]
    return PaginatedResponse.build(items=items, total=total, params=params)


@router.get("/users/{user_id}", response_model=AdminUserDetailResponse)
async def get_user_detail(
    user_id: str,
    db: DBSession,
    _admin: CurrentAdmin,
):
    detail = await service.get_user_detail(db, user_id)
    return AdminUserDetailResponse(**detail)


# ── Transactions ──────────────────────────────────────────────

@router.get("/transactions")
async def list_all_transactions(
    db: DBSession,
    _admin: CurrentAdmin,
    params: PaginationParams = Depends(),
    user_id: str | None = Query(default=None),
    search: str | None = Query(default=None),
):
    from app.modules.transactions.service import list_transactions
    from app.modules.transactions.schemas import TransactionResponse

    transactions, total = await list_transactions(
        db,
        user_id=user_id or "",
        search=search,
        page=params.page,
        page_size=params.page_size,
    ) if user_id else ([], 0)

    if not user_id:
        # Platform-wide query
        from sqlalchemy import select
        from app.modules.transactions.models import Transaction
        from sqlalchemy import func

        query = select(Transaction)
        if search:
            from sqlalchemy import or_
            query = query.where(
                or_(
                    Transaction.reference.ilike(f"%{search}%"),
                    Transaction.description.ilike(f"%{search}%"),
                )
            )
        count = (await db.execute(
            select(func.count()).select_from(query.subquery())
        )).scalar_one()

        query = query.order_by(Transaction.created_at.desc())
        query = query.offset(params.offset).limit(params.page_size)
        result = await db.execute(query)
        transactions = list(result.scalars().all())
        total = count

    items = [TransactionResponse.model_validate(t) for t in transactions]
    return PaginatedResponse.build(items=items, total=total, params=params)


# ── Pay-in ────────────────────────────────────────────────────

@router.post("/pay-in", response_model=PayInResultResponse)
async def initiate_pay_in(
    data: PayInRequest,
    db: DBSession,
    admin: CurrentAdmin,
):
    """
    Initiate a test salary pay-in for a verified user with an active salary account.
    Exercises the full provider event flow — same logic as a real salary credit.
    Admin-initiated runs are labelled trigger='admin_test' and are isolated from
    live customer salary receipts.
    """
    result = await service.initiate_pay_in(db, admin, data)
    return PayInResultResponse(**result)


@router.get("/pay-in/history")
async def pay_in_history(
    db: DBSession,
    _admin: CurrentAdmin,
    params: PaginationParams = Depends(),
):
    from sqlalchemy import select
    from app.modules.split_engine.models import SplitExecution
    from app.modules.split_engine.schemas import SplitExecutionResponse
    from sqlalchemy import func

    count = (await db.execute(
        select(func.count()).select_from(SplitExecution).where(
            SplitExecution.trigger == "admin_test"
        )
    )).scalar_one()

    result = await db.execute(
        select(SplitExecution).where(SplitExecution.trigger == "admin_test")
        .order_by(SplitExecution.created_at.desc())
        .offset(params.offset).limit(params.page_size)
    )
    executions = result.scalars().all()
    items = [SplitExecutionResponse.model_validate(e) for e in executions]
    return PaginatedResponse.build(items=items, total=count, params=params)


@router.get("/pay-in/{execution_id}")
async def get_pay_in_detail(
    execution_id: str,
    db: DBSession,
    _admin: CurrentAdmin,
):
    from sqlalchemy import select
    from app.modules.split_engine.models import SplitExecution, SplitRuleExecution
    from app.modules.split_engine.schemas import SplitExecutionResponse, SplitRuleExecutionResponse
    from app.core.exceptions import NotFoundError

    result = await db.execute(
        select(SplitExecution).where(
            SplitExecution.id == execution_id,
            SplitExecution.trigger == "admin_test",
        )
    )
    ex = result.scalar_one_or_none()
    if ex is None:
        raise NotFoundError("Pay-in run")

    rule_execs_result = await db.execute(
        select(SplitRuleExecution).where(
            SplitRuleExecution.split_execution_id == execution_id
        ).order_by(SplitRuleExecution.priority.asc())
    )
    rule_execs = [
        SplitRuleExecutionResponse.model_validate(r)
        for r in rule_execs_result.scalars().all()
    ]

    response = SplitExecutionResponse.model_validate(ex)
    response.rule_executions = rule_execs
    return response


# ── Settings ──────────────────────────────────────────────────

@router.get("/settings", response_model=AdminProfileResponse)
async def get_admin_profile(admin: CurrentAdmin):
    return AdminProfileResponse.model_validate(admin)


@router.patch("/settings", response_model=AdminProfileResponse)
async def update_admin_profile(
    data: AdminProfileUpdateRequest,
    db: DBSession,
    admin: CurrentAdmin,
):
    updated = await service.update_admin_profile(db, admin, data)
    return AdminProfileResponse.model_validate(updated)


@router.post("/auth/setup", response_model=AdminTokenResponse, include_in_schema=True)
async def setup_first_admin(
    data: AdminLoginRequest,
    db: DBSession,
):
    """
    One-time endpoint to create the first admin account.
    Returns 409 if any admin already exists — cannot be used to create a second admin.
    """
    from sqlalchemy import select, func
    count_result = await db.execute(select(func.count()).select_from(Admin))
    count = count_result.scalar_one()
    if count > 0:
        from app.core.exceptions import DuplicateEmailError
        raise DuplicateEmailError()

    from app.core.enums import AdminRole
    from app.core.security import hash_password, validate_password_strength
    errors = validate_password_strength(data.password)
    if errors:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail=" ".join(errors))

    admin = Admin(
        first_name="Platform",
        last_name="Admin",
        email=data.email.lower(),
        hashed_password=hash_password(data.password),
        role=AdminRole.SUPER_ADMIN,
        is_active=True,
    )
    db.add(admin)
    await db.flush()

    from app.core.security import create_admin_access_token
    token = create_admin_access_token(admin.id)
    return AdminTokenResponse(
        access_token=token,
        expires_in=settings.access_token_expire_minutes * 60,
    )
