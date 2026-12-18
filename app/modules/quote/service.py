# 报价摘要业务逻辑：生成回执号、限速、持久化
import asyncio
import time
from collections import defaultdict, deque

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.modules.quote.models import QuoteSubmission
from app.modules.quote.repository import QuoteSubmissionRepository
from app.modules.quote.schemas import QuoteSubmissionRequest, QuoteSubmissionResponse

logger = get_logger(__name__)

# 公开匿名接口：进程内简易滑动窗口限速（演示级，多实例部署应换 Redis）
RATE_LIMIT = 10          # 每个 IP 每分钟最多 10 次
RATE_WINDOW = 60.0       # 秒
_hits: dict[str, deque[float]] = defaultdict(deque)
_lock = asyncio.Lock()


class RateLimitError(Exception):
    pass


async def _check_rate_limit(client_ip: str) -> None:
    now = time.monotonic()
    async with _lock:
        bucket = _hits[client_ip]
        while bucket and now - bucket[0] > RATE_WINDOW:
            bucket.popleft()
        if len(bucket) >= RATE_LIMIT:
            raise RateLimitError
        bucket.append(now)
        # 清理长期不活跃的桶，避免内存缓慢增长
        if len(_hits) > 1000:
            for key in [k for k, v in _hits.items() if not v and k != client_ip][:500]:
                _hits.pop(key, None)


class QuoteSubmissionService:
    def __init__(self, session: AsyncSession):
        self.repository = QuoteSubmissionRepository(session)

    async def submit(
        self,
        payload: QuoteSubmissionRequest,
        client_ip: str,
    ) -> QuoteSubmissionResponse:
        await _check_rate_limit(client_ip)

        # 回执号：QS- 时间戳(36进制) + 随机 4 位，难猜且无隐私含义
        import secrets
        stamp = format(int(time.time() * 1000), "x").upper()
        reference = f"QS-{stamp}-{secrets.token_hex(2).upper()}"

        submission = QuoteSubmission(
            reference=reference,
            coverage_type=payload.coverage_type,
            zip_code=payload.zip_code,
            language=payload.language,
            answer_json=payload.answers,
            summary_text=payload.summary_text,
        )
        saved = await self.repository.create(submission)
        logger.info("报价摘要已提交 reference=%s lang=%s ip=%s", saved.reference, payload.language, client_ip)

        message = (
            "咨询摘要已收到。此记录不构成报价或承保。"
            if payload.language == "zh"
            else "Quote summary received. Nothing is bound or underwritten."
        )
        return QuoteSubmissionResponse(
            reference=saved.reference,
            coverage_type=saved.coverage_type,
            created_at=saved.created_at,
            message=message,
        )
