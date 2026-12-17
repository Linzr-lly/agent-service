"""FastAPI 鉴权依赖：从 Authorization: Bearer <token> 中解析 user_id。

所有需要用户身份的接口都应依赖 get_current_user_id，
不再信任客户端可随意伪造的 x-user-id 请求头。
"""
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.exceptions import AuthenticationError
from app.core.security import decode_access_token

# auto_error=False：令牌缺失时由我们自己抛 AuthenticationError，
# 以便走全局异常处理器，返回与其他业务错误一致的响应结构（401）。
bearer_scheme = HTTPBearer(
    auto_error=False,
    description="JWT Bearer Token，格式为 Authorization: Bearer <token>",
)


def get_current_user_id(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> int:
    """校验 Bearer Token 并返回其中的用户 ID。"""
    if credentials is None:
        raise AuthenticationError("缺少认证令牌，请在 Authorization 头中携带 Bearer Token")
    return decode_access_token(credentials.credentials)
