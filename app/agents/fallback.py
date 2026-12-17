"""兜底节点：意图识别失败时的友好回复与自动转人工。

连续多轮都判定为 fallback 说明意图路由持续失效，
此时自动转入 human_handoff，避免用户陷入“听不懂”的死循环。
未识别输入通过事件上报，便于离线分析、优化意图路由规则。
"""
from typing import NotRequired

from langchain_core.messages import AIMessage
from langgraph.constants import END
from langgraph.types import Command

from app.agents.events import emit_event
from app.agents.schemas import InsuranceAgentState
from app.core.logging import get_logger

logger = get_logger(__name__)

MAX_FALLBACK_COUNT = 2

FALLBACK_REPLY = (
    "抱歉，我暂时没理解您的需求。您可以换个说法，"
    "或直接说明想咨询产品、理赔还是人工客服。"
)


class FallbackState(InsuranceAgentState):
    """兜底节点状态：记录连续未识别轮次。"""

    fallback_count: NotRequired[int]


def resolve_fallback_count(state: FallbackState) -> int:
    """计算连续 fallback 次数：上一轮也是 fallback 则累加，否则重置为 1。"""
    if state.get("previous_workflow") == "fallback":
        return state.get("fallback_count", 0) + 1
    return 1


async def fallback_node(state: FallbackState) -> Command:
    """兜底：上报未识别输入，按连续次数决定继续提示还是转人工。"""
    count = resolve_fallback_count(state)
    last_message = state["messages"][-1].content if state.get("messages") else ""

    emit_event(
        {
            "type": "intent_unrecognized",
            "data": {"message": last_message, "fallback_count": count},
        }
    )

    if count >= MAX_FALLBACK_COUNT:
        logger.info("连续 %s 轮意图识别失败，自动转人工", count)
        return Command(
            update={
                "messages": [
                    AIMessage(content="多次未能理解您的需求，正在为您转接人工客服...")
                ],
                "fallback_count": count,
            },
            goto="human_handoff",
        )

    return Command(
        update={
            "messages": [AIMessage(content=FALLBACK_REPLY)],
            "fallback_count": count,
        },
        goto=END,
    )
