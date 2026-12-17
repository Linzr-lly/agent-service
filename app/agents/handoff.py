"""人工转接节点：生成工单、发出转接事件、给出用户可见的接驳话术。

工单信息通过自定义事件推送给前端，便于展示“转人工卡片”；
座席系统可订阅该事件获取 ticket_id 与会话摘要。
"""
from uuid import uuid4

from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.constants import END
from langgraph.types import Command

from app.agents.events import emit_event
from app.agents.schemas import HandoffTicket, InsuranceAgentState
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

SUMMARY_PROMPT = """你是客服工单助手。请用不超过80字概括用户诉求与已发生的关键对话，
供人工座席快速接手。只输出摘要正文，不要解释。
""".strip()

# 高风险关键词：命中直接置为 high，无需调用模型判断
HIGH_RISK_KEYWORDS = ("投诉", "举报", "欺诈", "骗保", "律师", "起诉", "监管", "媒体")


class HandoffAgent:
    """人工转接 Agent，模型延迟初始化。"""

    def __init__(self) -> None:
        self._model = None

    def _get_model(self):
        if self._model is None:
            self._model = init_chat_model(
                model=settings.llm.chat_model,
                model_provider="deepseek",
                api_key=settings.llm.api_key,
                extra_body={"thinking": {"type": "disabled"}},
            )
        return self._model

    def _decide_priority(self, text: str) -> str:
        """规则优先：命中高风险关键词直接置高，避免为明显case再调模型。"""
        return "high" if any(word in text for word in HIGH_RISK_KEYWORDS) else "normal"

    async def _summarize(self, state: InsuranceAgentState) -> str:
        """生成会话摘要；模型不可用时降级为最后一条用户消息。"""
        fallback = ""
        for message in reversed(state.get("messages", [])):
            if isinstance(message, HumanMessage) and message.text:
                fallback = message.text
                break
        try:
            response = await self._get_model().ainvoke(
                [
                    SystemMessage(content=SUMMARY_PROMPT),
                    HumanMessage(
                        content="\n".join(
                            f"{m.type}: {m.text}"
                            for m in state.get("messages", [])
                            if getattr(m, "text", None)
                        )
                    ),
                ]
            )
            return response.content.strip() or fallback
        except Exception:
            logger.exception("生成会话摘要失败，降级使用最后一条用户消息")
            return fallback

    async def handoff(self, state: InsuranceAgentState, reason: str = "") -> Command:
        """执行转接：生成工单并发出事件。"""
        text = " ".join(
            m.text for m in state.get("messages", []) if getattr(m, "text", None)
        )
        priority = self._decide_priority(text)
        summary = await self._summarize(state)
        ticket = HandoffTicket(
            ticket_id=f"TK-{uuid4().hex[:8].upper()}",
            priority=priority,
            reason=reason or "用户请求或意图路由判定需要人工介入",
            summary=summary,
        )

        emitted = emit_event(
            {"type": "human_handoff", "data": ticket.model_dump()}
        )
        if not emitted:
            logger.warning("转接事件未发出：当前不在流式上下文，工单仍已生成")

        reply = (
            f"已为您转接人工客服，工单号 {ticket.ticket_id}。"
            f"座席将尽快接手，请稍候。"
        )
        return Command(
            update={
                "messages": [AIMessage(content=reply)],
                "active_workflow": "human_handoff",
            },
            goto=END,
        )


def init_handoff_agent() -> HandoffAgent:
    return HandoffAgent()
