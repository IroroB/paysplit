from contextlib import asynccontextmanager

import sentry_sdk
import structlog
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.core.exceptions import PaySplitException
from app.redis_client import close_redis, get_redis

logger = structlog.get_logger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── Startup ───────────────────────────────────────────────
    logger.info("PaySplit API starting", env=settings.app_env)

    # Initialise Redis
    await get_redis()

    # Start scheduler
    from app.modules.scheduler.scheduler import start_scheduler
    if not settings.is_testing:
        start_scheduler()

    # Initialise Sentry
    if settings.sentry_dsn:
        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            environment=settings.app_env,
            traces_sample_rate=0.2,
        )
        logger.info("Sentry initialised")

    yield

    # ── Shutdown ──────────────────────────────────────────────
    from app.modules.scheduler.scheduler import stop_scheduler
    if not settings.is_testing:
        stop_scheduler()

    await close_redis()
    logger.info("PaySplit API shut down")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="PaySplit — automated salary allocation API",
        docs_url="/docs" if not settings.is_production else None,
        redoc_url="/redoc" if not settings.is_production else None,
        lifespan=lifespan,
    )

    # ── CORS ──────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_url, "http://localhost:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Global exception handler ──────────────────────────────
    @app.exception_handler(PaySplitException)
    async def paysplit_exception_handler(request: Request, exc: PaySplitException):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error_code": exc.error_code,
                "detail": exc.detail,
            },
        )

    @app.exception_handler(Exception)
    async def generic_exception_handler(request: Request, exc: Exception):
        logger.error("Unhandled exception", error=str(exc), path=request.url.path)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error_code": "INTERNAL_ERROR",
                "detail": "An unexpected error occurred. Please try again.",
            },
        )

    # ── Health check ──────────────────────────────────────────
    @app.get("/health", tags=["Health"])
    async def health():
        return {
            "status": "ok",
            "app": settings.app_name,
            "version": settings.app_version,
            "env": settings.app_env,
        }

    # ── Routers ───────────────────────────────────────────────
    from app.modules.auth.router import router as auth_router
    from app.modules.users.router import router as users_router
    from app.modules.wallets.router import router as wallets_router
    from app.modules.beneficiaries.router import router as beneficiaries_router
    from app.modules.split_rules.router import router as split_rules_router
    from app.modules.split_engine.router import router as splits_router
    from app.modules.transactions.router import router as transactions_router
    from app.modules.webhooks.router import router as webhooks_router
    from app.modules.admin.router import router as admin_router

    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(users_router, prefix="/api/v1")
    app.include_router(wallets_router, prefix="/api/v1")
    app.include_router(beneficiaries_router, prefix="/api/v1")
    app.include_router(split_rules_router, prefix="/api/v1")
    app.include_router(splits_router, prefix="/api/v1")
    app.include_router(transactions_router, prefix="/api/v1")
    app.include_router(webhooks_router, prefix="/api/v1")
    app.include_router(admin_router, prefix="/api/v1")

    return app


app = create_app()
