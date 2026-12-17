# 定义路由函数
from fastapi import APIRouter, Depends, Request
from fastapi.sse import EventSourceResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user_id
from app.infra.database import get_session
from app.modules.chat.schemas import ChatRequest
from app.modules.chat.service import ChatService

router = APIRouter(prefix="/api/v1/chat", tags=["AI对话相关"])


def get_chat_service(
        request: Request,
        session: AsyncSession = Depends(get_session)
):
    agent = request.app.state.agent
    return ChatService(session, agent)


@router.post("", response_class=EventSourceResponse)
async def chat(
        request: ChatRequest,
        user_id: int = Depends(get_current_user_id),
        service: ChatService = Depends(get_chat_service),
):
    """流式对话：用户身份由 JWT 令牌提供，不再信任客户端可随意伪造的 x-user-id。"""
    async for sse in service.chat_stream(user_id, request):
        yield sse
