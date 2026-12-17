"""Agent 自定义流事件 → SSE 帧的纯转换层。

`app/agents/events.py` 与各工具通过 LangGraph 的 get_stream_writer()
发出 custom 流 payload，形如 ``{"type": "...", "data": {...}}``。
本模块负责把白名单内的 payload 转成 SSE 帧的 ``(event, data)``，
由 ChatService 包装成 ServerSentEvent 输出。

设计要点：
- 白名单与前端 ``src/api.ts`` 的 KNOWN_EVENTS 保持一致，是单一契约来源；
  未登记的事件不推送到公网 SSE 流，避免内部数据外泄。
- 只依赖标准库，便于无 langchain / fastapi 的环境直接做单元测试。
"""
import json
from typing import Any

# 与前端 src/api.ts 的 KNOWN_EVENTS、README「SSE 自定义事件」表一一对应
CUSTOM_EVENT_TYPES: frozenset[str] = frozenset(
    {
        "additional_info",
        "claim_slots",
        "claim_guide",
        "human_handoff",
        "intent_unrecognized",
    }
)


def to_sse_frame(payload: Any) -> tuple[str, str] | None:
    """把一条 custom 流 payload 转成 ``(event, data)``。

    ``data`` 是 JSON 字符串；非白名单、格式非法或无法序列化时返回 None。
    SSE 的 event 名取自固定白名单，不会引入换行等破坏帧结构的字符。
    """
    if not isinstance(payload, dict):
        return None

    event = payload.get("type")
    if not isinstance(event, str) or event not in CUSTOM_EVENT_TYPES:
        return None

    if "data" in payload:
        data = payload["data"]
    else:
        # 兼容扁平写法：{"type": "human_handoff", "ticket_id": "..."}
        data = {key: value for key, value in payload.items() if key != "type"}

    try:
        # ensure_ascii=False 保留中文；换行会被转义成字面量 \n，保证 data 单行
        return event, json.dumps(data, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return None
