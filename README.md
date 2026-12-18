# agent-service

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white) ![LangGraph](https://img.shields.io/badge/LangGraph-1B3A4B) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white) ![Milvus](https://img.shields.io/badge/Milvus-00A7A0) ![JWT](https://img.shields.io/badge/JWT-000000?logo=jsonwebtokens&logoColor=white)

> 基于 **FastAPI + LangGraph + RAG** 的多意图保险智能客服，支持流式对话、理赔子图与人工转接。
> **演示项目**：全部产品与条款数据均为虚构脱敏数据，不含任何真实商业条款。

## 项目介绍

用户提一个问题，服务先判断意图，再交给对应的 Agent 工作流处理，最后以 SSE 流式返回答案与结构化事件：

- **低成本意图路由**：寒暄 / 致谢等固定意图由正则规则直接应答，不消耗 LLM 调用；规则未命中才用 LLM 结构化输出兜底
- **多 Agent 编排**：LangGraph 状态图按意图分发，`claim` 是带私有状态的四节点子图，实现理赔要素跨轮抽取、信息不全自动追问、条款检索与带引用指引；连续识别失败可动态转人工
- **混合检索 RAG**：父块存 PostgreSQL 保留完整上下文、子块存 Milvus 做语义召回，BM25 与语义重排融合后映射回父块，答案可溯源
- **可用的安全与工程化**：JWT + Argon2 鉴权、密钥外置、组件懒加载冷启动解耦，配套建表脚本 / 种子数据 / 一键初始化，clone 后按六步即可启动

分层结构为 `router → service → repository → schema → model`；RAG 与 Agent 的重资源组件在首次使用时才初始化，import 阶段不连接任何外部服务。

## 架构设计

### 系统分层

```mermaid
flowchart TB
    subgraph L0["客户端"]
        CLIENT["Web / curl<br/>HTTP + SSE · Bearer Token"]
    end

    subgraph L1["接入层 · FastAPI"]
        MAIN["app/main.py<br/>lifespan · 全局异常处理"]
        AUTH["core/auth.py + core/security.py<br/>HTTPBearer · JWT · Argon2"]
        MODULES["modules/<br/>auth · chat · chat_thread · product"]
        MAIN --> AUTH --> MODULES
    end

    subgraph L2["编排层 · LangGraph"]
        ROUTE["intent_router<br/>规则前置 + LLM 兜底"]
        ORCH["orchestrator 主图<br/>StateGraph + Checkpointer"]
        CLAIM["claim 子图<br/>四节点 · 私有状态"]
        NODES["recommendation_plan · chitchat<br/>human_handoff · fallback"]
        EVENTS["events.py<br/>统一 SSE 事件出口"]
        ROUTE --> ORCH --> NODES
        ORCH --> CLAIM
        NODES -.-> EVENTS
        CLAIM -.-> EVENTS
    end

    subgraph L3["RAG 层"]
        PIPE["pipeline<br/>MinerU 解析 → 父子块切分"]
        RETR["retriever<br/>BM25 + 语义重排 → 父块映射"]
        UTIL["utils.product_filter_expr<br/>过滤表达式防注入"]
        PIPE --> RETR
        UTIL -.-> RETR
    end

    subgraph L4["基础设施"]
        PG[("PostgreSQL<br/>业务表 · 父块 · Checkpointer")]
        MILVUS[("Milvus<br/>子块向量")]
        OLLAMA["Ollama<br/>qwen3-embedding"]
        LLM["DeepSeek LLM<br/>结构化输出"]
        MINERU["MinerU<br/>PDF 解析"]
    end

    CLIENT --> MAIN
    MODULES --> ROUTE
    NODES --> RETR
    CLAIM --> RETR
    RETR --> PG
    RETR --> MILVUS
    PIPE --> PG
    PIPE --> MILVUS
    PIPE --> OLLAMA
    PIPE --> MINERU
    ORCH --> LLM
    EVENTS -.-> CLIENT

    classDef client fill:#e8f5e9,stroke:#2e7d32,color:#1b5e20;
    classDef api fill:#e3f2fd,stroke:#1565c0,color:#0d47a1;
    classDef graph fill:#f3e5f5,stroke:#6a1b9a,color:#4a148c;
    classDef rag fill:#fff3e0,stroke:#e65100,color:#bf360c;
    classDef infra fill:#eceff1,stroke:#455a64,color:#263238;
    class CLIENT client;
    class MAIN,AUTH,MODULES api;
    class ROUTE,ORCH,CLAIM,NODES,EVENTS graph;
    class PIPE,RETR,UTIL rag;
    class PG,MILVUS,OLLAMA,LLM,MINERU infra;
```

### 意图编排流程

```mermaid
flowchart TB
    START(["用户消息"]) --> ROUTE["intent_router<br/>规则前置 + LLM 兜底"]
    ROUTE --> SW{"active_workflow"}
    SW -->|"recommendation_plan"| ADV["Agent + 工具<br/>查询产品 · 检索条款 · 带引用作答"]
    SW -->|"chitchat"| CHAT["chitchat 子图<br/>规则寒暄直返 + LLM 闲聊"]
    SW -->|"human_handoff"| HAND["人工转接<br/>工单编号 + 优先级 + 会话摘要"]
    SW -->|"fallback"| FB{"连续失败 ≥ 2 轮?"}
    FB -->|"是 · Command goto"| HAND
    FB -->|"否"| FBR["友好兜底<br/>上报 intent_unrecognized"]
    SW -->|"claim"| S1

    subgraph CLAIM["claim 子图（私有状态隔离）"]
        direction TB
        S1["extract_slots<br/>LLM 结构化抽取 · 跨轮合并"] --> S2{"信息齐全?"}
        S2 -->|"否"| S3["ask_missing<br/>友好追问"]
        S2 -->|"是"| S4["lookup_policy<br/>按产品检索条款 · 失败降级"]
        S4 --> S5["compose_reply<br/>生成带引用理赔指引"]
    end

    S5 --> OUT(["SSE 流式输出 + 自定义事件"])
    ADV --> OUT
    CHAT --> OUT
    HAND --> OUT
    FBR --> OUT
    S3 --> OUT
```

> 节点通过 `app/agents/events.py` 向前端推送结构化事件，事件契约见下方「业务工作流说明」。

## 核心特性

- **意图路由**：规则前置 + LLM 兜底，降低简单问答的 LLM 调用成本
- **多 Agent 编排**：基于 LangGraph 的状态图与子图状态隔离
- **完整业务工作流**：理赔（要素抽取 + 条款检索 + 指引生成）、人工转接（工单 + 优先级）、意图兜底（连续失败自动转人工）
- **混合检索 RAG**：父块存 PostgreSQL，子块存 Milvus，BM25 + 语义重排
- **流式对话**：SSE 输出正文分片 + 5 类自定义事件（进度卡片、工单、条款引用）
- **JWT 鉴权**：Argon2 密码哈希 + Bearer Token，用户身份从令牌 `sub` 声明获取
- **冷启动解耦**：RAG 组件懒加载，import 阶段不连接 Ollama / Milvus、不建 LLM，便于单测与冷启动
- **分层架构**：`router / service / repository / schema / model` 职责分离

## 目录结构

```text
agent-service/
├── app/
│   ├── agents/        # 意图路由与各类 Agent
│   ├── core/          # 配置、日志、异常、JWT 鉴权工具
│   ├── infra/         # 数据库连接池、LangGraph Checkpointer
│   ├── modules/       # auth / chat / chat_thread / product 业务模块
│   └── rag/           # 知识解析、切分、混合检索
├── data/raw/kb/       # 知识库源文档（虚构样例）
├── scripts/
│   ├── init_db.py     # 一键建表 + 灌种子数据 + 创建演示用户
│   └── ingest_demo.py # KB 样例导入（可离线只导父块）
├── schema.sql         # 业务表建表脚本
├── seed.sql           # 示例产品数据
└── .env.example       # 环境变量模板
```

## 快速开始

### 1. 安装依赖

```bash
uv sync
```

### 2. 配置环境变量

```bash
cp .env.example .env
```

编辑 `.env` 填入真实值。其中 `SECRET_KEY` 用以下命令生成：

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

> 必填项：`DB_PASSWORD`、`SECRET_KEY`、`DEEPSEEK_API_KEY`、`MINERU_TOKEN`。
> `.env` 已在 `.gitignore` 中，不会被提交。

### 3. 准备外部服务

- PostgreSQL（业务库 + Checkpointer 共用）
- Milvus（子块向量检索）
- Ollama，并拉取嵌入模型：`ollama pull qwen3-embedding:0.6b`

### 4. 初始化数据库

```bash
python scripts/init_db.py
```

该脚本会执行 `schema.sql` 与 `seed.sql`，并创建演示用户：

```text
用户名：demo
密码：Demo@123456
```

> LangGraph 的 Checkpointer 表由应用启动时自动创建，无需手动处理。

### 5. 导入知识库样例

```bash
# 推荐先跑这一步：只切父块写入 PostgreSQL，无需 MinerU / Ollama / Milvus
python scripts/ingest_demo.py --parents-only

# 完整导入（需 Ollama + Milvus）：父块入 PG，子块入 Milvus
python scripts/ingest_demo.py
```

### 6. 启动服务

```bash
python -m app.main
```

接口文档：<http://127.0.0.1:8001/docs>

## API 示例

```bash
# 1. 登录拿 token
TOKEN=$(curl -s -X POST http://127.0.0.1:8001/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"demo","password":"Demo@123456"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")

# 2. 查询产品（公开接口）
curl http://127.0.0.1:8001/api/v1/products

# 3. 创建会话（需鉴权）
curl -X POST http://127.0.0.1:8001/api/v1/chat-threads \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title":"我的第一条会话"}'

# 4. 流式对话（需鉴权）
curl -N -X POST http://127.0.0.1:8001/api/v1/chat \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"thread_id":"<上一步返回的id>","message":"重疾险的等待期是多久？"}'
```

> `chat` 接口请求体字段以 `app/modules/chat/schemas.py` 为准。

## 数据说明

`seed.sql` 中的产品与 `data/raw/kb/` 下的条款均为**虚构演示数据**，不含任何真实商业条款。
正式使用时请替换为自己的脱敏资料，详见 `data/raw/kb/README.md`。

## 业务工作流说明

主图按意图路由到不同工作流，其中 `claim` 是带私有状态的子图：

| 意图 | 实现 | 关键能力 |
|------|------|----------|
| `recommendation_plan` | Agent + 工具 | 查询候选产品、检索条款、带引用作答 |
| `claim` | 四节点子图 | LLM 抽取理赔要素 → 信息不全自动追问 → 按产品检索条款 → 生成带引用理赔指引 |
| `human_handoff` | 单节点 | 生成工单（编号/优先级/摘要），高风险关键词自动置顶 |
| `fallback` | 单节点 | 友好兜底 + 上报未识别输入，连续 2 轮失败自动转人工 |
| `chitchat` | 子图 | 规则寒暄直返 + LLM 闲聊，超过次数引导回业务 |

### SSE 自定义事件

节点通过统一事件出口（`app/agents/events.py`）发出形如 `{"type": ..., "data": ...}` 的 custom 流事件；
`ChatService.chat_stream` 在主事件流中按序转发为 SSE 帧：`event=<type>`、`data=<data 的 JSON>`。
白名单由 `app/modules/chat/sse_events.py` 集中维护，与前端 `src/api.ts` 的 `KNOWN_EVENTS` 一一对应，
未登记事件不会推送到公网流；非流式上下文（普通 `ainvoke` / 单测）自动降级跳过：

| 事件 type | 说明 |
|-----------|------|
| `additional_info` | 条款检索引用，格式与 `query_product_clause` 一致 |
| `claim_slots` | 理赔要素抽取进度 |
| `claim_guide` | 理赔指引生成完成 |
| `human_handoff` | 转接工单（ticket_id / priority / reason / summary） |
| `intent_unrecognized` | 未识别输入上报（message / fallback_count） |

## 已知限制

- 自定义事件转发已按 LangGraph v3 协议在真实依赖下实测（`tests/e2e_smoke.py` 25/25），含子图事件透传；完整服务启动仍需 PG / Milvus / Ollama 外部服务
- 完整链路依赖 MinerU token 与 Ollama 嵌入模型；离线模式（`--parents-only`）可先验证切分逻辑
- 理赔要素抽取依赖 LLM 结构化输出；未识别到产品ID时跳过条款检索，生成通用指引

## 报价摘要提交接口（匿名）

供静态报价站提交摘要，无需登录态（静态站无用户体系）：

```http
POST /api/v1/quote-submissions
Content-Type: application/json

{
  "coverage_type": "home",          // home | auto | life
  "zip_code": "97201",              // 演示用，1–32 字符
  "language": "zh",                 // en | zh
  "answers": { "propertyType": "Single-family home" },  // 稳定标识，≤30 项
  "summary_text": "按当前语言生成的纯文本摘要（≤8000 字符）"
}
```

返回 `201` + `{ reference, coverage_type, created_at, message }`（`reference` 形如 `QS-xxx-xxxx`）。
数据存入 `quote_submissions` 表（见 `schema.sql`）。**不收集姓名/邮箱/电话/出生日期/健康/VIN/支付信息**，`extra=forbid` 拒绝夹带字段；非法枚举、注入式邮编、超长摘要均返回 `422`；同 IP 每分钟最多 10 次，超出返回 `429`。
跨域来源由 `CORS_ORIGINS` 配置（默认放行本地 5173/8899），生产改为真实域名。
回归：`uv run python tests/e2e_quote_submit.py`（真实 SQLAlchemy 写入 + httpx，19/19）。

## 升级后回归

LangGraph 的 v3 事件流协议标记为实验性。升级 `langgraph` / `fastapi` 后，跑一次冒烟确认事件链路未被破坏：

```bash
uv sync                              # 更新依赖
uv run python tests/e2e_smoke.py     # 25 项断言，全 PASS 即兼容
```

脚本会打印依赖版本与基线对比；若版本漂移且用例全过，把 `tests/e2e_smoke.py` 里的 `BASELINE` 更新为新版本并提交。详见 `tests/README.md`。
