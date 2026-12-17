"""理赔工作流子图：抽取理赔要素 → 判断信息完整性 → 检索条款 → 生成理赔指引。

作为一个编译为 checkpointer=True 的子图接入主编排器，
理赔要素（claim_slots）与检索引用（claim_refs）作为私有状态与主图隔离。
"""
from typing import Literal, NotRequired

from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph

from app.agents.events import emit_event
from app.agents.schemas import ClaimSlots, InsuranceAgentState
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

SLOT_EXTRACT_PROMPT = """你是理赔信息抽取器。从用户对话中抽取理赔要素。
规则：
- 只抽取用户明确说出的信息，不要臆测。
- missing_fields 列出仍需追问的关键字段，从 insured_product / incident_type / incident_date 中选择。
- 保单号或理赔编号是否已提供看 has_policy_number。
- 若能识别产品ID（数字）填 product_id，否则填 0。
- 关键字段（险种、出险类型、出险时间）齐全时 missing_fields 为空数组。
""".strip()

CLAIM_GUIDE_PROMPT = """你是保险理赔专员。根据用户已提供的理赔要素和检索到的条款，生成理赔指引。
要求：
1. 先确认用户已提供的信息，再列出还需补充的材料。
2. 理赔所需材料、时效、责任范围必须基于检索到的条款，不要编造。
3. 每个事实陈述后紧跟引用标记，如：需提供诊断证明。[ref-001]
4. 若没有检索到相关条款，如实说明并建议提供保单号转人工，不要编造。
5. 语气专业、简洁，分点说明。
""".strip()

ASK_MISSING_PROMPT = """你是保险理赔专员。用户想办理理赔但信息不全。
请用一句话友好追问缺失的信息：{fields}。
不要编造任何理赔规则，只追问信息。
""".strip()


class ClaimState(InsuranceAgentState):
    """理赔子图私有状态。"""

    claim_slots: NotRequired[ClaimSlots]
    claim_refs: NotRequired[dict]


class ClaimAgent:
    """理赔子图：延迟初始化模型，避免 import 阶段强依赖外部服务。"""

    def __init__(self) -> None:
        self._model = None
        self._extractor = None

    def _get_model(self):
        if self._model is None:
            self._model = init_chat_model(
                model=settings.llm.chat_model,
                model_provider="deepseek",
                api_key=settings.llm.api_key,
                extra_body={"thinking": {"type": "disabled"}},
            )
        return self._model

    def _get_extractor(self):
        if self._extractor is None:
            self._extractor = self._get_model().with_structured_output(schema=ClaimSlots)
        return self._extractor

    async def extract_slots(self, state: ClaimState):
        """从本轮及历史消息中抽取理赔要素。"""
        previous = state.get("claim_slots")
        base = previous.model_dump() if previous else {}
        slots = await self._get_extractor().ainvoke(
            [
                SystemMessage(content=SLOT_EXTRACT_PROMPT),
                HumanMessage(
                    content=f"已收集信息：{base}\n用户最新消息：{state['messages'][-1].content}"
                ),
            ]
        )
        # 合并历史已收集字段：用户补一句只填一部分，不应丢掉之前的要素
        merged = ClaimSlots(**{**base, **slots.model_dump(exclude_defaults=True)})
        emit_event(
            {
                "type": "claim_slots",
                "data": {
                    "slots": merged.model_dump(),
                    "stage": "collecting" if merged.missing_fields else "ready",
                },
            }
        )
        return {"claim_slots": merged}

    def has_missing(self, state: ClaimState) -> Literal["ask_missing", "lookup_policy"]:
        """条件路由：关键信息不全则追问，齐全则检索条款。"""
        slots = state.get("claim_slots")
        if slots is None or slots.missing_fields:
            return "ask_missing"
        return "lookup_policy"

    async def ask_missing(self, state: ClaimState):
        """追问缺失的理赔要素。"""
        slots = state.get("claim_slots")
        fields = "、".join(slots.missing_fields) if slots else "险种、出险类型和出险时间"
        response = await self._get_model().ainvoke(
            [
                SystemMessage(content=ASK_MISSING_PROMPT.format(fields=fields)),
                *state["messages"],
            ]
        )
        return {"messages": [response]}

    async def lookup_policy(self, state: ClaimState):
        """按产品检索理赔条款；检索失败时降级为空引用，不阻断主流程。"""
        slots = state.get("claim_slots")
        refs: dict = {}
        if slots and slots.product_id > 0:
            try:
                from app.rag import get_retriever

                retriever = get_retriever()
                query = f"{slots.incident_type} 理赔 所需材料 赔付标准 责任免除"
                chunks = await retriever.retrieve(query, k=3, product_id=slots.product_id)
                refs = {
                    f"ref-{i:03d}": {
                        "product_id": chunk.product_id,
                        "clause_name": chunk.clause_name,
                        "section_path": chunk.section_path,
                        "content": chunk.content,
                    }
                    for i, chunk in enumerate(chunks, start=1)
                }
            except Exception:
                logger.exception("理赔条款检索失败，降级为通用指引")
                emit_event({"type": "claim_policy_error", "data": {"fallback": True}})
        emit_event({"type": "additional_info", "data": refs})
        return {"claim_refs": refs}

    async def compose_reply(self, state: ClaimState):
        """基于要素与条款生成理赔指引。"""
        slots = state.get("claim_slots")
        refs = state.get("claim_refs", {})
        reference_text = (
            "\n".join(f"[{key}] {value['content']}" for key, value in refs.items())
            or "（未检索到相关条款）"
        )
        response = await self._get_model().ainvoke(
            [
                SystemMessage(content=CLAIM_GUIDE_PROMPT),
                HumanMessage(
                    content=(
                        f"已收集理赔要素：{slots.model_dump() if slots else {}}\n"
                        f"检索到的条款：\n{reference_text}"
                    )
                ),
            ]
        )
        emit_event(
            {
                "type": "claim_guide",
                "data": {
                    "ticket_required": not slots.has_policy_number if slots else True,
                    "ref_count": len(refs),
                },
            }
        )
        return {"messages": [response]}

    def build(self):
        """编译理赔子图；checkpointer=True 使用父图 checkpointer 保存私有状态。"""
        builder = StateGraph(ClaimState)
        builder.add_node("extract_slots", self.extract_slots)
        builder.add_node("ask_missing", self.ask_missing)
        builder.add_node("lookup_policy", self.lookup_policy)
        builder.add_node("compose_reply", self.compose_reply)

        builder.add_edge(START, "extract_slots")
        builder.add_conditional_edges(
            "extract_slots",
            self.has_missing,
            {"ask_missing": "ask_missing", "lookup_policy": "lookup_policy"},
        )
        builder.add_edge("ask_missing", END)
        builder.add_edge("lookup_policy", "compose_reply")
        builder.add_edge("compose_reply", END)
        return builder.compile(checkpointer=True)


def init_claim_agent():
    return ClaimAgent().build()
