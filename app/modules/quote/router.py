# 报价摘要提交接口（公开匿名，静态托管站点调用）
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.database import get_session
from app.modules.quote.schemas import QuoteSubmissionRequest, QuoteSubmissionResponse
from app.modules.quote.service import QuoteSubmissionService, RateLimitError

router = APIRouter(prefix="/api/v1/quote-submissions", tags=["quote"])


async def get_quote_service(session: AsyncSession = Depends(get_session)):
    return QuoteSubmissionService(session)


@router.post(
    "",
    response_model=QuoteSubmissionResponse,
    status_code=status.HTTP_201_CREATED,
    responses={429: {"description": "提交过于频繁"}},
)
async def submit_quote(
    payload: QuoteSubmissionRequest,
    request: Request,
    service: QuoteSubmissionService = Depends(get_quote_service),
) -> QuoteSubmissionResponse:
    """接收匿名报价摘要。不含鉴权——静态演示站无登录态；仅做校验与限速。"""
    client_ip = request.client.host if request.client else "unknown"
    try:
        return await service.submit(payload, client_ip)
    except RateLimitError:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="提交过于频繁，请稍后再试 / Too many submissions, please try again later",
        )
