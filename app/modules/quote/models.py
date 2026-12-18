# 数据库映射：报价摘要提交记录
import uuid

from sqlalchemy import JSON, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.common.models import Base, CreateAtMixin


class QuoteSubmission(Base, CreateAtMixin):
    """匿名报价摘要提交记录。

    刻意不存姓名、邮箱、电话、出生日期、健康详情、VIN 或支付信息。
    answer_json 保存结构化答案（值均为演示用稳定标识），summary_text 保存
    前端按当前语言生成的纯文本摘要。
    """

    __tablename__ = "quote_submissions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    reference: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    coverage_type: Mapped[str] = mapped_column(String(16))
    zip_code: Mapped[str] = mapped_column(String(32))
    language: Mapped[str] = mapped_column(String(8), default="en")
    answer_json: Mapped[dict] = mapped_column(JSON)
    summary_text: Mapped[str] = mapped_column(Text)
