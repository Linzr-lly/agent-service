from collections.abc import AsyncIterator

from fastapi.sse import ServerSentEvent
from langchain_core.messages import HumanMessage, AIMessage
from langgraph.graph.state import CompiledStateGraph
from langgraph.stream import CustomTransformer
from sqlalchemy.ext.asyncio import AsyncSession
from aiostream import stream as astream
from app.core.logging import get_logger
from app.modules.chat.schemas import ChatRequest
from app.modules.chat.sse_events import to_sse_frame
from app.modules.chat_thread.exceptions import ChatThreadNotFoundError
from app.modules.chat_thread.repository import ChatThreadRepository

logger = get_logger(__name__)


class ChatService:
    def __init__(self, session: AsyncSession, agent: CompiledStateGraph):
        self.repository = ChatThreadRepository(session)
        self.agent = agent

    async def chat_stream(
        self,
        user_id: int,
        request: ChatRequest,
    ) -> AsyncIterator[ServerSentEvent]:
        # 1.校验会话是否属于当前用户
        thread = await self.repository.find_owned(
            request.thread_id,
            user_id,
        )
        if thread is None:
            raise ChatThreadNotFoundError

        # 2.校验通过后，调用Agent

        # 2.1.准备Agent输入
        _input = {"messages": [HumanMessage(content=request.message)]}
        config = {"configurable": {"thread_id": str(request.thread_id)}}

        # 2.2.使用v3协议获取异步事件流
        stream = await self.agent.astream_events(
            _input,
            config,
            version="v3",
        transformers = [CustomTransformer],
        )

        async for event in stream:
            method = event['method']
            # 判断事件类型，可以是messages、interrupts、custom等等
            if method == 'messages':
                data = event['params']['data'][0]
                if isinstance(data, AIMessage):
                    yield ServerSentEvent(data=data.text, event="message")
                elif data.get('delta') and data['delta'].get('text'):
                    yield ServerSentEvent(data=data['delta'].get('text'), event="message")

            elif method == 'custom':
                # 节点通过 get_stream_writer() 发出的自定义事件，与主事件流同一日志，
                # 因此按序转发即可保证与正文分片的相对时序。
                payload = (event.get('params') or {}).get('data')
                frame = to_sse_frame(payload)
                if frame is None:
                    logger.debug(
                        "跳过未登记或格式非法的自定义事件",
                        payload_type=payload.get("type") if isinstance(payload, dict) else None,
                    )
                    continue
                event_name, data = frame
                # 用 raw_data：data 已是预序列化 JSON，若传给 data= 会被 FastAPI
                # 路由层再次 json.dumps 造成双重编码，前端只能解一层拿到字符串而非对象。
                yield ServerSentEvent(raw_data=data, event=event_name)

        # 2.6.返回结束标识
        yield ServerSentEvent(data="[DONE]", event="done")