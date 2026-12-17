# 数据库映射关系相关模块
from sqlalchemy import BigInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from app.common.models import Base, CreateAtMixin


class User(Base, CreateAtMixin):
    """系统用户"""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # unique + index：用户名唯一，且登录查询走索引
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    # 只存 Argon2 哈希后的密码，绝不存明文
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
