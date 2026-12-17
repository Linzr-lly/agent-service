from typing import NotRequired

from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, SystemMessage
from langgraph.graph import StateGraph

from app.agents.schemas import InsuranceAgentState
from app.core.config import settings
from app.core.logging import get_logger
SYSTEM_MESSAGE = """
你是保险智能客服，负责处理与保险业务无关的普通聊天。

要求：
1. 回复友好、自然，最多两句话。
2. 不假装有个人经历、情感、实时信息或外部能力。
3. 不回答医疗、法律、投资等高风险专业建议。
4. 每次回复都自然引导用户回到保险产品、投保或理赔业务。
5. 超出能力范围时，如实说明无法提供。
""".strip()

MAX_CHITCHAT_COUNT = 3
logger = get_logger(__name__)
#1.定义state

class ChitchatState(InsuranceAgentState):
    """闲聊子Agent状态"""

    chitchat_count: NotRequired[int]
    #2.定义节点
class ChitchatAgent:
    def __init__(self) -> None:
        self.model = init_chat_model(
            model=settings.llm.chat_model,
            model_provider="deepseek",
            api_key=settings.llm.api_key,
            extra_body={"thinking": {"type": "disabled"}},
        )

    async def handle_chitchat(self,state:ChitchatState):
        #调用大模型
        #2.1    获取闲聊次数
        count = state.get("chitchat_count",0)
        if state.get("previous_workflow")!="chitchat":
            count = 0
        #2.2 如果计数超过范围 直接返回
        if count >= MAX_CHITCHAT_COUNT:
            return {
                "messages":[AIMessage(content="劳资主要负责搞保险的噻~莫要乱聊嘞！")]
            }
        #2.3 如果计数没有超过范围 调用大模型
        response = await self.model.ainvoke(
            [
                SystemMessage(content=SYSTEM_MESSAGE),*state["messages"]
            ]
        )
        #2.4 返回结果
        return {
            "messages":[response],
            "chitchat_count":count+1
        }
    def build(self):
        #3.构件图 节点
        builder = StateGraph(ChitchatState)
        builder.add_node("handle_chitchat",self.handle_chitchat)

        #4.添加边
        builder.set_entry_point("handle_chitchat")
        builder.set_finish_point("handle_chitchat")

        #5. 编译 checkpointer = True 使用父图 checkpointer，保存子图的私有状态
        return builder.compile(checkpointer = True)

def init_chitchat_agent():
    return ChitchatAgent().build()