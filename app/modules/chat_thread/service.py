from uuid import UUID
from langchain_core.messages import ChatMessage, HumanMessage, AIMessage
from langgraph.graph.state import CompiledStateGraph
from sqlalchemy.ext.asyncio import AsyncSession
from app.modules.chat_thread.exceptions import ChatThreadNotFoundError
from app.modules.chat_thread.models import ChatThread
from app.modules.chat_thread.repository import ChatThreadRepository
from app.modules.chat_thread.schemas import ChatMessageResponse, ChatHistoryResponse
from decimal import Decimal
from app.modules.product.models import Product


class ChatThreadService:

    def __init__(self,session:AsyncSession,agent:CompiledStateGraph):
        self.session:AsyncSession = session
        self.repository = ChatThreadRepository(session)
        self.agent:CompiledStateGraph = agent
    async def add(self,user_id:int,title:str):
        #用上下文管理 开启事务，运行完成 自动提交，出现异常 自动回滚
        async with self.session.begin():
            #创建ChatThread对象
            chat_thread = ChatThread(user_id=user_id,title=title)
            await self.repository.add(chat_thread)
            return chat_thread

    async def list_by_user(self,user_id:int):
        chat_threads_list = await self.repository.list_by_user(user_id)
        return chat_threads_list

    async def rename(
            self,
            thread_id: UUID,
            user_id: int,
            title: str
    ) -> ChatThread:
        async with self.session.begin():
            # 1.根据thread_id和user_id查询，判断是否匹配
            thread = await self.repository.find_owned(thread_id, user_id)
            if thread is None:
                # 为None，说明不存在，或者不属于当前用户，抛出异常
                # raise: 就是指扔出去一个异常，代码会立刻终止，结束运行，把异常扔给调用者
                raise ChatThreadNotFoundError
            # 2.查询后直接修改字段，触发数据库更新
            thread.title = title
            # 3.刷新数据，重新从数据库中查出最新值
            await self.session.flush()
            await self.session.refresh(thread)

        return thread




    async def delete(self,thread_id,user_id):
        async with self.session.begin():
            thread = await self.repository.find_owned(thread_id,user_id)
            if thread is None:
                raise ChatThreadNotFoundError
            #删除表中数据
            await self.repository.delete(thread)
            # 删除会话的 历史消息数据
            await self.agent.checkpointer.adelete_thread(thread_id)
    async def get_history(self, thread_id, user_id):
        #1.检查回话是否属于当前用户
        thread = await self.repository.find_owned(thread_id,user_id)
        if thread is None:
            raise ChatThreadNotFoundError
        #2.查询会话历史记录
        config = {"configurable":{"thread_id":thread_id}}
        result = await self.agent.aget_state(config)
        #3.封装数据结果
        messages = []
        for message in result.values.get("messages", []):
            if isinstance(message,HumanMessage):
                role = "user"
            elif isinstance(message,AIMessage):
                role = "assistant"
            else:
                continue
            if message.text:
                messages.append(ChatMessageResponse(role=role,content=message.text))
        return ChatHistoryResponse(messages=messages,thread_id=thread_id)



    async def list_candidates(
        self,
        categories: list[str],
        premium_min: Decimal | None,
        limit_per_category: int,
    ) -> list[Product]:
        candidate_products: list[Product] = []

        for category in dict.fromkeys(categories):
            products = await self.repository.find_limited_by_category(
                category=category,
                premium_min=premium_min,
                limit=limit_per_category,
            )
            candidate_products.extend(products)

        return candidate_products