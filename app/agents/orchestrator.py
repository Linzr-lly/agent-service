# 主编排器：意图路由 + 各工作流节点装配
from langchain_core.messages import AIMessage, BaseMessage
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.constants import END, START
from langgraph.graph import StateGraph
from langgraph.types import Command

from app.agents.claim import init_claim_agent
from app.agents.chitchat import init_chitchat_agent
from app.agents.fallback import fallback_node
from app.agents.handoff import init_handoff_agent
from app.agents.intent_router import get_intent_router
from app.agents.schemas import InsuranceAgentState, Intent
from app.agents.insurance_advisor import init_insurance_agent


async def route_node(state: InsuranceAgentState) -> Command[Intent]:
    # 1.意图识别：结合上一轮工作流与最近一条 AI 回复作为上下文
    previous_workflow = state.get("active_workflow", "")
    previous_ai_message = find_previous_ai_message(state.get("messages"))
    context = f"上一次工作流的名称:{previous_workflow},上次对话AI的回复:{previous_ai_message}"
    result = await get_intent_router().route(state["messages"][-1].content, context)

    # 规则寒暄直接返回固定回复（字符串），走 chitchat 收尾
    if isinstance(result, str):
        return Command(
            update={
                "previous_workflow": previous_workflow,
                "active_workflow": "chitchat",
                "fallback_count": 0,
                "messages": [AIMessage(content=result)],
            },
            goto=END,
        )

    # 2.正常意图：更新工作流标记后路由到对应节点
    return Command(
        update={
            "previous_workflow": previous_workflow,
            "active_workflow": result.intent,
            "fallback_count": 0 if result.intent != "fallback" else state.get("fallback_count", 0),
        },
        goto=result.intent,
    )


def find_previous_ai_message(messages: list[BaseMessage]) -> str:
    """查找本轮用户消息之前最近一条可展示的 AI 回复。"""
    for message in reversed(messages[:-1]):
        if not isinstance(message, AIMessage):
            continue
        if message.tool_calls:
            continue
        if message.text:
            return message.text
    return ""


async def handoff_node(state: InsuranceAgentState):
    """人工转接：委托 HandoffAgent 生成工单与事件。"""
    return await init_handoff_agent().handoff(state)


def init_orchestrator_agent(checkpoint: AsyncPostgresSaver):
    builder = StateGraph(InsuranceAgentState)

    # 添加节点：三个原占位节点已替换为真实实现
    builder.add_node("route", route_node)
    builder.add_node("claim", init_claim_agent())
    builder.add_node("recommendation_plan", init_insurance_agent())
    builder.add_node("human_handoff", handoff_node)
    builder.add_node("fallback", fallback_node)
    builder.add_node("chitchat", init_chitchat_agent())

    # 添加边
    builder.add_edge(START, "route")
    builder.add_edge("chitchat", END)
    builder.add_edge("claim", END)
    builder.add_edge("recommendation_plan", END)
    builder.add_edge("human_handoff", END)
    # fallback 节点通过 Command 决定：继续提示(END) 或 转人工(human_handoff)
    # 故不在此处固定连边，由节点的 Command.goto 决定
    return builder.compile(checkpointer=checkpoint)
