# -*- coding: utf-8 -*-
"""v3 事件流端到端冒烟：验证 CustomTransformer 把 get_stream_writer 事件转发进 SSE。

用途：LangGraph / FastAPI 版本升级后回归此脚本，确认以下链路未被破坏：
    emit_event() -> astream_events(v3) 主流 -> ChatService -> SSE 字节流

外部服务替代（其余全部为真实实现）：
- PostgreSQL checkpointer -> InMemorySaver
- DeepSeek LLM            -> FakeListChatModel（仍产出真实 messages 协议事件）
不替代：LangGraph 状态图 / astream_events(v3) / CustomTransformer / ProtocolEvent
        fastapi.sse.ServerSentEvent / ChatService.chat_stream / FastAPI 路由编码

运行（项目根目录）：
    uv run python tests/e2e_smoke.py
    uv run python tests/e2e_smoke.py --versions   # 只打印版本，不跑用例
退出码：0 全部通过；1 有失败。
"""
import argparse
import asyncio
import importlib.metadata as metadata
import json
import sys
from pathlib import Path
from types import SimpleNamespace

# 以脚本位置定位项目根，脱离任何工作区绝对路径
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# 冒烟通过时的版本基线（升级后若漂移，脚本会提示但仍执行，便于对比）
BASELINE = {
    "langgraph": "1.2.12",
    "fastapi": "0.141.1",
}

ok, fail = 0, []


def check(name, cond, extra=""):
    global ok
    if cond:
        ok += 1
        print(f"  PASS {name}")
    else:
        fail.append(name)
        print(f"  FAIL {name} {extra}")


def report_versions() -> dict:
    """打印当前依赖版本并与基线对比，返回实际版本字典。"""
    actual = {}
    print("=== 依赖版本（基线 / 当前 / 状态）===")
    for pkg, base in BASELINE.items():
        try:
            cur = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            cur = "未安装"
        actual[pkg] = cur
        status = "一致" if cur == base else ("未安装" if cur == "未安装" else f"漂移 ↑基线 {base}")
        print(f"  {pkg:14s} {base:10s} / {cur:10s} / {status}")
    return actual


async def run_checks():
    print("=== 0. 真实依赖 import 探测 ===")
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.constants import END, START
    from langgraph.graph import StateGraph
    from langgraph.graph.message import MessagesState
    from langgraph.stream import CustomTransformer
    from langchain_core.language_models.fake_chat_models import FakeListChatModel
    from langchain_core.messages import HumanMessage
    from fastapi.sse import ServerSentEvent, EventSourceResponse
    check("langgraph.stream.CustomTransformer 可导入", True)
    check("fastapi.sse.ServerSentEvent 可导入", True)

    from app.agents.events import emit_event
    from app.modules.chat.sse_events import to_sse_frame
    from app.modules.chat.service import ChatService

    # ---------- 1. 最小图：custom 事件是否出现在主流 ----------
    print("\n=== 1. 最小图：get_stream_writer → custom 协议事件 ===")

    class SmokeState(MessagesState):
        pass

    llm = FakeListChatModel(responses=["这是真实的理赔指引正文。"])

    async def claim_node(state: SmokeState):
        emitted = emit_event({"type": "claim_slots", "data": {"stage": "collecting", "险种": "重疾险"}})
        assert emitted, "节点内应处于流式上下文，emit_event 必须成功"
        resp = await llm.ainvoke(state["messages"])
        return {"messages": [resp]}

    builder = StateGraph(SmokeState)
    builder.add_node("claim", claim_node)
    builder.add_edge(START, "claim")
    builder.add_edge("claim", END)
    graph = builder.compile(checkpointer=InMemorySaver())

    stream = await graph.astream_events(
        {"messages": [HumanMessage(content="重疾险怎么理赔")]},
        {"configurable": {"thread_id": "smoke-1"}},
        version="v3",
        transformers=[CustomTransformer],
    )
    raw_events = [e async for e in stream]
    methods = [e["method"] for e in raw_events]
    check("主流包含 custom 事件（CustomTransformer 未抑制）", "custom" in methods, methods)
    check("主流包含 messages 事件", "messages" in methods, methods)
    customs = [e for e in raw_events if e["method"] == "custom"]
    check("custom 事件数量 >= 1", len(customs) >= 1, len(customs))
    if customs:
        c = customs[0]
        expected = {"type": "claim_slots", "data": {"stage": "collecting", "险种": "重疾险"}}
        check("ProtocolEvent 结构含 seq / params", "seq" in c and "params" in c, list(c))
        check("params['namespace'] 为列表", isinstance(c["params"].get("namespace"), list), c["params"])
        check("params['data'] 等于 emit_event 的 payload", c["params"].get("data") == expected, c["params"].get("data"))
        frame = to_sse_frame(c["params"]["data"])
        check("真实 payload 可转成 SSE 帧", frame is not None and frame[0] == "claim_slots", frame)
        print(f"  样例 custom 帧: event={frame[0]} data={frame[1]}")

    # ---------- 2. 子图事件透传 ----------
    print("\n=== 2. 子图事件透传 ===")

    class SubState(MessagesState):
        pass

    async def sub_node(state: SubState):
        emit_event({"type": "human_handoff", "data": {"ticket_id": "TK-E2E0001", "priority": "high"}})
        resp = await llm.ainvoke(state["messages"])
        return {"messages": [resp]}

    sub_builder = StateGraph(SubState)
    sub_builder.add_node("handoff", sub_node)
    sub_builder.add_edge(START, "handoff")
    sub_builder.add_edge("handoff", END)
    subgraph = sub_builder.compile(checkpointer=True)

    parent_builder = StateGraph(SmokeState)
    parent_builder.add_node("claim_subgraph", subgraph)
    parent_builder.add_edge(START, "claim_subgraph")
    parent_builder.add_edge("claim_subgraph", END)
    parent_graph = parent_builder.compile(checkpointer=InMemorySaver())

    stream2 = await parent_graph.astream_events(
        {"messages": [HumanMessage(content="我要转人工")]},
        {"configurable": {"thread_id": "smoke-2"}},
        version="v3",
        transformers=[CustomTransformer],
    )
    raw2 = [e async for e in stream2]
    sub_customs = [e for e in raw2 if e["method"] == "custom"]
    check("子图内 custom 事件透传到主图主流", len(sub_customs) >= 1, [e["method"] for e in raw2])
    if sub_customs:
        ns = sub_customs[0]["params"].get("namespace")
        check("子图事件 namespace 非空（可区分来源）", isinstance(ns, list) and len(ns) > 0, ns)
        check("子图事件 data 可转 SSE 帧", to_sse_frame(sub_customs[0]["params"]["data"])[0] == "human_handoff")
        print(f"  子图事件 namespace={ns}")

    # ---------- 3. 真实 ChatService ----------
    print("\n=== 3. 真实 ChatService.chat_stream → ServerSentEvent ===")

    class FakeRepo:
        async def find_owned(self, thread_id, user_id):
            return object()

    svc = ChatService(session=object(), agent=graph)
    svc.repository = FakeRepo()
    request = SimpleNamespace(thread_id="smoke-1", message="重疾险怎么理赔")
    frames = [sse async for sse in svc.chat_stream(1, request)]
    names = [f.event for f in frames]
    check("SSE 帧序列含 claim_slots", "claim_slots" in names, names)
    check("SSE 帧序列含 message", "message" in names, names)
    check("最后一帧是 done/[DONE]", bool(frames) and frames[-1].event == "done" and frames[-1].data == "[DONE]", names)
    check("所有帧均为真实 ServerSentEvent 实例", all(isinstance(f, ServerSentEvent) for f in frames))
    for f in frames:
        payload = f.raw_data if f.raw_data is not None else f.data
        print(f"  SSE event={f.event!r} data={str(payload)[:110]!r}")
    slot_frame = next((f for f in frames if f.event == "claim_slots"), None)
    check("claim_slots 帧走 raw_data（预序列化 JSON）",
          slot_frame is not None and slot_frame.raw_data is not None and slot_frame.data is None)
    check("claim_slots 帧为合法 JSON 且内容正确",
          slot_frame is not None and json.loads(slot_frame.raw_data)["stage"] == "collecting")

    # ---------- 4. FastAPI 路由层真实编码 ----------
    print("\n=== 4. FastAPI 路由层真实 SSE 编码（httpx ASGI）===")
    import httpx
    from fastapi import FastAPI

    app = FastAPI()

    @app.post("/api/v1/chat", response_class=EventSourceResponse)
    async def chat_endpoint():
        for f in frames:
            yield f

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post("/api/v1/chat")
    check("HTTP 200", resp.status_code == 200, resp.status_code)
    check("Content-Type 为 text/event-stream", "text/event-stream" in resp.headers.get("content-type", ""),
          resp.headers.get("content-type"))
    text = resp.text
    check("编码后含 event: claim_slots", "event: claim_slots" in text, repr(text[:160]))
    check("编码后含 event: message", "event: message" in text)
    check("编码后含 event: done 与 [DONE]", "event: done" in text and "[DONE]" in text)
    check("自定义事件中文原样输出（未被二次编码）", '"险种": "重疾险"' in text, repr(text[:200]))
    check("自定义事件 data 未被加外层引号", 'data: "{' not in text, repr(text[:200]))


def main() -> int:
    parser = argparse.ArgumentParser(description="v3 事件流端到端冒烟")
    parser.add_argument("--versions", action="store_true", help="只打印依赖版本，不跑用例")
    args = parser.parse_args()

    actual = report_versions()
    if args.versions:
        return 0
    drift = [p for p, v in actual.items() if v != BASELINE[p]]
    if drift:
        print(f"\n[提示] 依赖版本已漂移：{', '.join(drift)}；以下用例将按当前版本执行，请关注失败项。")

    print()
    asyncio.run(run_checks())
    print(f"\nRESULT {ok}/{ok + len(fail)}")
    if fail:
        print("FAILED:", fail)
        return 1
    print("E2E_SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
