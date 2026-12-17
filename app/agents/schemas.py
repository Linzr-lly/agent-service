# 定义模型
from typing import Literal

from langgraph.graph import MessagesState
from pydantic import BaseModel, Field

# 大模型结构化输出（意图识别的路由依据）
Intent = Literal[
    "chitchat",
    "recommendation_plan",
    "claim",
    "human_handoff",
    "fallback",
]
# 定义规范大模型的schema
class RouteResult(BaseModel):
    intent: Intent = Field(description="本轮消息应当那个进入的工作流")
    reason: str = Field(description="判断该意图的原因")


class ClaimSlots(BaseModel):
    """理赔要素抽取结果，用于判断信息是否齐全。"""

    insured_product: str = Field(default="", description="用户提到的保险产品或险种")
    incident_type: str = Field(default="", description="出险类型，如疾病、意外、身故")
    incident_date: str = Field(default="", description="出险时间")
    has_policy_number: bool = Field(default=False, description="是否已提供保单号或理赔编号")
    product_id: int = Field(default=0, description="能从对话中识别出的产品ID，识别不出填0")
    missing_fields: list[str] = Field(
        default_factory=list,
        description="仍需向用户追问的字段列表，全部齐全时为空",
    )


class HandoffTicket(BaseModel):
    """人工转接工单。"""

    ticket_id: str = Field(description="工单编号")
    priority: Literal["low", "normal", "high"] = Field(description="优先级")
    reason: str = Field(description="转接原因")
    summary: str = Field(description="会话摘要，便于人工座席快速接手")


# 定义state
class InsuranceAgentState(MessagesState):
    previous_workflow: Intent
    active_workflow: Intent
    # 连续意图识别失败的轮次，用于 fallback 自动转人工判定
    fallback_count: int = 0
