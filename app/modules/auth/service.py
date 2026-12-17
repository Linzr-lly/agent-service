# 认证相关业务逻辑
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AuthenticationError, UserAlreadyExistsError
from app.core.security import create_access_token, hash_password, verify_password
from app.modules.auth.models import User
from app.modules.auth.repository import UserRepository
from app.modules.auth.schemas import TokenResponse, UserLogin, UserRegister


class AuthService:
    def __init__(self, session: AsyncSession):
        self.session: AsyncSession = session
        self.repository = UserRepository(session)

    async def register(self, request: UserRegister) -> TokenResponse:
        """注册用户并签发令牌。查询与写入放在同一事务块内，避免重复开启事务。"""
        async with self.session.begin():
            if await self.repository.find_by_username(request.username) is not None:
                raise UserAlreadyExistsError("用户名已被注册")
            user = User(
                username=request.username,
                hashed_password=hash_password(request.password),
            )
            await self.repository.add(user)
        return self._issue_token(user.id)

    async def login(self, request: UserLogin) -> TokenResponse:
        """校验密码并签发令牌。"""
        user = await self.repository.find_by_username(request.username)
        # 用户不存在与密码错误返回同一提示，避免用户名枚举
        if user is None or not verify_password(request.password, user.hashed_password):
            raise AuthenticationError("用户名或密码错误")
        return self._issue_token(user.id)

    @staticmethod
    def _issue_token(user_id: int) -> TokenResponse:
        return TokenResponse(access_token=create_access_token(user_id))
