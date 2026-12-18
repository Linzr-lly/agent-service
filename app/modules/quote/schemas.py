# 报价摘要提交的请求/响应模型
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

CoverageType = Literal["home", "auto", "life"]
Language = Literal["en", "zh"]

# 答案值均为前端稳定标识，禁止客户端塞入大段文本；键与值长度双重限制。
AnswerKey = Annotated[str, Field(min_length=1, max_length=40)]
AnswerValue = Annotated[str, Field(min_length=1, max_length=120)]


class QuoteSubmissionRequest(BaseModel):
    """匿名提交请求：不含任何个人身份或敏感信息。"""

    model_config = {"extra": "forbid"}  # 多传字段直接拒绝，防止夹带敏感信息

    coverage_type: CoverageType
    zip_code: Annotated[str, Field(min_length=1, max_length=32)]
    language: Language = "en"
    answers: Annotated[dict[AnswerKey, AnswerValue], Field(max_length=30)]
    summary_text: Annotated[str, Field(min_length=1, max_length=8000)]

    @field_validator("zip_code")
    @classmethod
    def zip_must_be_demo_code(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("zip_code 不能为空")
        # 演示用邮编：只允许字母、数字、空格与连字符，杜绝注入内容
        if not all(ch.isalnum() or ch in " -" for ch in value):
            raise ValueError("zip_code 只能包含字母、数字、空格与连字符")
        return value

    @field_validator("summary_text")
    @classmethod
    def summary_must_be_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("summary_text 不能为空")
        return value


class QuoteSubmissionResponse(BaseModel):
    """提交回执：只返回编号与时间，不回显摘要内容。"""

    model_config = {"from_attributes": True}

    reference: str
    coverage_type: str
    created_at: datetime
    message: str = "Quote summary received. Nothing is bound or underwritten."
