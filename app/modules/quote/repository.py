# 报价摘要数据访问层
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.quote.models import QuoteSubmission


class QuoteSubmissionRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, submission: QuoteSubmission) -> QuoteSubmission:
        self.session.add(submission)
        await self.session.flush()
        return submission

    async def find_by_reference(self, reference: str) -> QuoteSubmission | None:
        result = await self.session.execute(
            select(QuoteSubmission).where(QuoteSubmission.reference == reference)
        )
        return result.scalar_one_or_none()
