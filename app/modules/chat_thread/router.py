from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user_id
from app.infra.database import get_session
from .schemas import *
from .service import ChatThreadService

router = APIRouter(prefix="/api/v1/chat-threads", tags=["会话管理的接口"])


def get_service(request: Request, session: AsyncSession = Depends(get_session)):
    agent = request.app.state.agent
    return ChatThreadService(session, agent)


@router.post("", response_model=ChatThreadResponse)
async def create_chat_thread(
        request: ChatThreadCreate,
        user_id: int = Depends(get_current_user_id),
        service: ChatThreadService = Depends(get_service),
):
    """创建会话"""
    return await service.add(user_id, request.title)


@router.get("", response_model=list[ChatThreadResponse])
async def list_chat_threads(
        user_id: int = Depends(get_current_user_id),
        service: ChatThreadService = Depends(get_service),
) -> list[ChatThreadResponse]:
    chat_threads_list = await service.list_by_user(user_id)
    return chat_threads_list


@router.patch("/{thread_id}", response_model=ChatThreadResponse)
async def rename(
    thread_id: UUID,
    request: ChatThreadCreate,
    user_id: int = Depends(get_current_user_id),
    service: ChatThreadService = Depends(get_service),
):
    """重命名会话"""
    return await service.rename(thread_id, user_id, request.title)


@router.delete("/{thread_id}", status_code=204)
async def delete_chat_thread(
        thread_id: str,
        user_id: int = Depends(get_current_user_id),
        service: ChatThreadService = Depends(get_service),
):
    await service.delete(thread_id, user_id)


@router.get("/{thread_id}/messages", response_model=ChatHistoryResponse)
async def get_chat_history(
        thread_id: str,
        user_id: int = Depends(get_current_user_id),
        service: ChatThreadService = Depends(get_service),
) -> ChatHistoryResponse:
    chat_history = await service.get_history(thread_id, user_id)
    return chat_history
