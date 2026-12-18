# v3 事件流冒烟测试

验证 `emit_event()` → `astream_events(v3)` → `CustomTransformer` → `ChatService` → SSE 字节流这条链路在**真实依赖**下未被破坏。LangGraph / FastAPI 升级后必须回归此脚本。

## 一键运行

在项目根目录（需先 `uv sync` 装好依赖）：

```bash
# 完整冒烟（25 项断言）
uv run python tests/e2e_smoke.py

# 只看依赖版本 / 判断是否需要重新锁定基线
uv run python tests/e2e_smoke.py --versions
```

退出码：`0` 全通过，`1` 有失败项。

## 版本基线

脚本内置 `BASELINE`（当前：`langgraph 1.2.12`、`fastapi 0.141.1`）。每次运行会打印「基线 / 当前 / 状态」：

- **一致**：正常。
- **漂移**：脚本会提示但仍按当前版本执行。升级后若全部 PASS，说明链路仍兼容，应把 `BASELINE` 更新为新版本并提交，作为新基线。
- **未安装**：先执行 `uv sync`。

## 覆盖内容

| 段 | 验证点 |
|----|--------|
| 0 | `langgraph.stream.CustomTransformer`、`fastapi.sse.ServerSentEvent` 可导入 |
| 1 | 最小图中 `emit_event()` → 主流出现 `method=='custom'`，`ProtocolEvent` 结构与 payload 正确 |
| 2 | 子图内事件透传到主图主流（`namespace` 非空） |
| 3 | 真实 `ChatService.chat_stream()` 产出 `claim_slots` / `message` / `done` 帧 |
| 4 | 真实 FastAPI 路由 + httpx ASGI 编码出合法 SSE 字节流，自定义事件未被二次编码 |

## 设计取舍

- **不连外部服务**：PostgreSQL checkpointer 用 `InMemorySaver` 替代，DeepSeek 用 `FakeListChatModel` 替代（仍产出真实 `messages` 协议事件）。因此本脚本验证的是**事件链路本身**，不是 PG/Milvus/Ollama 的连通性。
- **为何用真实库而非桩**：FastAPI 0.139+ 路由层会对 `ServerSentEvent.data` 再 `json.dumps`，曾导致自定义事件双重编码（前端拿到字符串而非对象）。这类问题只有真实路由编码才暴露，桩测不出来。

## 升级后失败排查

| 现象 | 可能原因 | 处理 |
|------|----------|------|
| `CustomTransformer` 导入失败 | LangGraph 改动了流式 API | 查 `langgraph.stream` 新导出，更新 `service.py` 与 `sse_events.py` |
| 主流无 `custom` 事件 | `required_stream_modes` 语义变化 / transformer 抑制了事件 | 查 `astream_events` 版本参数与 transformer 行为 |
| `claim_slots` 事件 data 是字符串 | 又出现双重编码 | 确认 custom 分支用 `raw_data=`，正文用 `data=` |
| `ProtocolEvent` 字段名变化 | v3 协议调整 | 对照新文档更新 `params['data']` 取值 |
