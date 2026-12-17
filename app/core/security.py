"""安全工具：密码哈希与 JWT 令牌的签发 / 校验。

依赖项目已有的 pyjwt 与 pwdlib[argon2]，密钥统一从 settings.security 读取，
不在任何代码或配置文件中写死。
"""
from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash

from app.core.config import settings
from app.core.exceptions import AuthenticationError

# Argon2 密码哈希器（pwdlib 推荐配置）
password_hash = PasswordHash.recommended()


def hash_password(plain_password: str) -> str:
    """把明文密码哈希成可安全存储的字符串。"""
    return password_hash.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """校验明文密码与存储的哈希是否匹配。"""
    return password_hash.verify(plain_password, hashed_password)


def create_access_token(user_id: int, expires_delta: timedelta | None = None) -> str:
    """签发访问令牌，用户标识放在 sub 声明中（sub 用字符串以符合 JWT 规范）。"""
    now = datetime.now(timezone.utc)
    expire = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.security.access_token_expire_minutes)
    )
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": expire,
    }
    return jwt.encode(
        payload,
        settings.security.secret_key,
        algorithm=settings.security.algorithm,
    )


def decode_access_token(token: str) -> int:
    """校验并解析令牌，返回其中的 user_id；任何异常都转成统一的认证异常。"""
    try:
        payload = jwt.decode(
            token,
            settings.security.secret_key,
            algorithms=[settings.security.algorithm],
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("登录已过期，请重新登录") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("无效的认证令牌") from exc

    subject = payload.get("sub")
    if subject is None:
        raise AuthenticationError("令牌缺少用户标识")
    try:
        return int(subject)
    except (TypeError, ValueError) as exc:
        raise AuthenticationError("令牌中的用户标识无效") from exc
