# 认证相关接口
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.database import get_session
from app.modules.auth.schemas import TokenResponse, UserLogin, UserRegister
from app.modules.auth.service import AuthService

router = APIRouter(prefix="/api/v1/auth", tags=["认证相关"])


def get_auth_service(session: AsyncSession = Depends(get_session)) -> AuthService:
    return AuthService(session)


@router.post("/register", response_model=TokenResponse, summary="注册用户并签发令牌")
async def register(
    request: UserRegister,
    service: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    return await service.register(request)


@router.post("/login", response_model=TokenResponse, summary="登录并签发令牌")
async def login(
    request: UserLogin,
    service: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    return await service.login(request)
