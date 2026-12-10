from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.dependencies import CurrentUser, DBSession, get_current_user
from app.database import get_db
from app.modules.auth import service
from app.modules.auth.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    MessageResponse,
    RefreshRequest,
    RegisterRequest,
    RegisterResponse,
    ResetPasswordRequest,
    ResendVerificationRequest,
    TokenResponse,
    VerifyEmailRequest,
)
from app.redis_client import get_redis

router = APIRouter(prefix="/auth", tags=["Authentication"])
settings = get_settings()


@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
async def register_user(
    data: RegisterRequest,
    db: DBSession,
    redis=Depends(get_redis),
):
    user = await service.register(db, data, redis)
    return user


@router.post("/verify-email", response_model=MessageResponse)
async def verify_email(data: VerifyEmailRequest, db: DBSession):
    await service.verify_email(db, data.token)
    return {"message": "Email verified successfully. You can now log in."}


@router.post("/resend-verification", response_model=MessageResponse)
async def resend_verification(
    data: ResendVerificationRequest,
    db: DBSession,
    redis=Depends(get_redis),
):
    await service.resend_verification(db, redis, data.email)
    return {"message": "If that email exists and is unverified, a new link has been sent."}


@router.post("/login", response_model=TokenResponse)
async def login(data: LoginRequest, request: Request, db: DBSession):
    access_token, refresh_token = await service.login(
        db,
        email=data.email,
        password=data.password,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.access_token_expire_minutes * 60,
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh_tokens(data: RefreshRequest, db: DBSession):
    access_token, refresh_token = await service.refresh_tokens(db, data.refresh_token)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.access_token_expire_minutes * 60,
    )


@router.post("/forgot-password", response_model=MessageResponse)
async def forgot_password(
    data: ForgotPasswordRequest,
    db: DBSession,
    redis=Depends(get_redis),
):
    await service.forgot_password(db, redis, data.email)
    return {"message": "If that email is registered, a password reset link has been sent."}


@router.post("/reset-password", response_model=MessageResponse)
async def reset_password(
    data: ResetPasswordRequest,
    db: DBSession,
    redis=Depends(get_redis),
):
    await service.reset_password(db, redis, data.token, data.password)
    return {"message": "Password has been reset. Please log in with your new password."}


@router.get("/me", response_model=RegisterResponse)
async def get_me(current_user: CurrentUser):
    return current_user
