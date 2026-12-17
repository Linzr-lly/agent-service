#数据模型，pydatic相关类的模块
#请求和响应相关模型
from datetime import datetime
from typing import Literal
from uuid import UUID


from pydantic import BaseModel, Field, field_validator


class ChatThreadCreate(BaseModel):
    """创建会话请求"""

    title: str = Field(default="新会话", min_length=1, max_length=200)

    @field_validator("title", mode="before")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        return value.strip()


class ChatThreadResponse(BaseModel):
    """会话响应"""

    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime

class ChatMessageResponse(BaseModel):
    role: Literal["user", "assistant"]
    content: str

class ChatHistoryResponse(BaseModel):
    messages: list[ChatMessageResponse]
    thread_id: str

