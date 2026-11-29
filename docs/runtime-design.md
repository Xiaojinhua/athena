# Athena Agent Runtime 核心设计文档

本文档深入阐述 Athena **Agent 运行底座（Data Plane / Runtime）** 的架构设计、核心抽象、多步 ReAct 执行机制、上下文与记忆治理、高并发高可用保障及框架演进方案。

对应代码目录：`backend/app/modules/runtime/`。

---

## 1. 设计目标

1. **完全无状态（Stateless）**：单次对话请求不依赖进程内存保存会话或配置，任意 API Pod 均可承接同一会话的后续轮次，支持 K8s HPA 随时水平扩缩容。
2. **框架无关（Engine Pluggable）**：通过 `AgentEngine` Protocol 将执行编排与平台底座解耦，V1 默认使用轻量自研 `NativeReActEngine`，后续可按需切换或并存 **AgentScope 2.0**、**LangGraph** 等框架。
3. **高并发低延迟流式输出**：全链路基于 Python `asyncio` + `httpx.AsyncClient` 非阻塞 I/O，统一通过 SSE 实时推送 Token 与工具调用事件，最小化 TTFT（Time-To-First-Token）。
4. **故障隔离与优雅降级**：模型主备 Fallback、工具并发超时控制、MCP 熔断器（Circuit Breaker）、租户级令牌桶限流与异步可观测性上报，确保任意单点依赖抖动不拖垮核心推理链路。
5. **多租户强隔离**：所有配置读取、会话记忆、工具调用、RAG 检索与 Trace 记录均强绑定 `TenantContext(tenant_id, user_id)`。

---

## 2. Runtime 内部组件架构

```mermaid
flowchart TB
    Req["客户端请求 (Chat / Playground / OpenAI API)"] --> Auth["Auth & TenantContext 中间件"]
    Auth --> RL["Token-Bucket 限流 (core/rate_limit.py)"]
    RL --> Router["Runtime Router (runtime/router.py)"]

    subgraph RuntimeCore["Agent Runtime 核心层"]
        Router --> Registry["EngineRegistry (runtime/engine.py)"]
        Registry --> Engine["AgentEngine 实现 (NativeReActEngine / AgentScope / LangGraph)"]

        Engine --> CtxMgr["ContextManager (runtime/memory.py) - 窗口预算 / 配对保护 / 输出截断"]
        Engine --> MemStore["MemoryStore (runtime/memory.py) - 短期会话历史 / 长期跨会话召回"]
        Engine --> ModelGW["ModelGateway (runtime/model_gateway.py) - 流式推理 / 重试 / Fallback"]
        Engine --> ToolGW["ToolGateway (runtime/tool_gateway.py) - 并发调度 / 超时 / MCP熔断"]
        Engine --> Tracer["TraceCollector (observability/tracer.py) - TTFT / Span树 / PII脱敏"]
    end

    ToolGW --> SkillTool["Skills (load_skill 按需加载)"]
    ToolGW --> RAGTool["Knowledge Base (search_knowledge 混合检索)"]
    ToolGW --> MCPTool["Remote MCP (JSON-RPC 2.0 tools/call)"]

    MemStore --> PG["PostgreSQL (sessions / session_messages)"]
    Tracer --> Stream["Redis Streams (athena:stream:traces)"]
    ModelGW --> LLM["上游 LLM Providers (OpenAI / DeepSeek / Anthropic / vLLM)"]
```

*(注：为了在极简环境零依赖运行，TraceCollector 同时支持直写 PostgreSQL 与通过 Redis Streams 微批落盘。)*

---

## 3. 可插拔引擎抽象（`AgentEngine`）

为避免平台被特定 Agent 框架绑定，[`runtime/engine.py`](../backend/app/modules/runtime/engine.py) 定义了极薄的统一契约：

- **统一输入：`AgentRunRequest`**
  - `tenant: TenantContext`（强隔离身份上下文）
  - `agent_id / session_id / trace_id`
  - `release_snapshot: dict`（不可变发布快照或 Playground 草稿）
  - `user_input`、`variables`、`max_steps`、`timeout_seconds`、`context_policy`
- **统一输出：`AsyncIterator[RuntimeEvent]`**
  - 无论底层引擎如何实现，对外一律输出标准化事件流（`meta`、`step_start`、`thinking`、`tool_call_start`、`tool_call_result`、`token`、`done`、`error`）。
- **引擎注册表：`EngineRegistry`**
  - 支持通过 Agent 配置中的 `engine_name` 字段按 Agent 粒度路由不同执行引擎（如默认 `native_react`，复杂长任务路由至 `agentscope` 或 `langgraph`）。

### 第三方框架接入规范（AgentScope 2.0 / LangGraph）

后续编写 `AgentScopeEngine` 或 `LangGraphEngine` 适配器时，必须遵循四条边界约束：
1. **禁用框架全局配置**：所有模型 Key、提示词、资产必须从 `AgentRunRequest.release_snapshot` 注入，严禁读写模块级全局状态，防止多租户串态。
2. **复用平台网关**：LLM 调用必须包装调用平台的 `ModelGateway`（复用加密凭证、TPM 限流与 Fallback）；MCP/RAG/Skills 工具调用必须经由平台 `ToolGateway`。
3. **复用平台可观测性**：将框架内部步骤事件映射为 `RuntimeEvent` 并写入平台 `TraceCollector`，不依赖外部商业观测云。
4. **外置状态持久化**：Checkpoint 与会话历史统一落盘至平台 PostgreSQL / Redis，保持 API 进程无状态。

---

## 4. 多步 ReAct 执行机制

[`NativeReActEngine`](../backend/app/modules/runtime/native_engine.py) 实现了无状态多步 ReAct 循环：

```mermaid
sequenceDiagram
    participant Client as 客户端
    participant Router as Runtime Router
    participant Engine as NativeReActEngine
    participant Mem as MemoryStore & ContextManager
    participant MGW as ModelGateway
    participant TGW as ToolGateway
    participant Tracer as TraceCollector

    Client->>Router: POST /runtime/agents/{id}/chat
    Router->>Router: 租户限流检查 + 加载 Release 快照 + 构建 ToolGateway
    Router->>Engine: execute_stream(AgentRunRequest)
    Engine-->>Client: event: meta (trace_id, session_id, release_version)
    Engine->>Mem: load_short_term() + recall_long_term()

    loop step = 1 .. max_steps (受 total timeout 约束)
        Engine-->>Client: event: step_start
        Engine->>Mem: prepare_context(system + skills_catalog + history)
        Engine->>MGW: stream_chat(targets, messages, openai_tools)
        loop SSE Delta 流
            MGW-->>Engine: delta_text / tool_calls_delta / usage
            opt delta_text 非空
                Engine->>Tracer: mark_first_token()
                Engine-->>Client: event: token
            end
        end
        Engine->>Tracer: add_span("llm", latency, tokens)

        alt 模型请求了 tool_calls
            Engine-->>Client: event: tool_call_start (每个工具)
            Engine->>TGW: execute_batch(calls) [asyncio.gather 并发]
            TGW-->>Engine: results (带独立超时与熔断保护)
            Engine->>Mem: truncate_tool_output(result, policy)
            Engine->>Tracer: add_span("skill" | "rag" | "tool")
            Engine-->>Client: event: tool_call_result
            Engine->>Engine: 追加 assistant(tool_calls) + tool 消息，进入下一 step
        else 模型输出最终回答
            Engine->>Engine: 跳出循环
        end
    end

    Engine->>Mem: append_short_term(new_messages)
    Engine-->>Client: event: done (usage, ttft_ms, total_latency_ms)
    Router->>Tracer: flush_to_db() / publish to Redis Stream
```

### 关键执行细节
- **流式 `tool_calls` 聚合**：OpenAI 兼容接口在 `stream=True` 时会将函数名与 JSON 参数拆分成多个增量分片；引擎通过 `_merge_tool_call_deltas` 按 `index` 聚合还原完整调用参数。
- **防死循环与超时兜底**：每步循环开始前校验 `deadline = start + timeout_seconds`；若达到 `max_steps` 仍未结束则抛出明确错误并通过 `event: error` 优雅终止流。
- **Prompt 变量渲染**：支持 `{{variable_name}}` 占位符安全替换，未提供的变量保持原样不崩溃。

---

## 5. 上下文管理与记忆机制

在 [`runtime/memory.py`](../backend/app/modules/runtime/memory.py) 中，严格区分**持久化记忆（Memory）**与**推理期上下文（Context）**两个正交职责：

### 5.1 `MemoryStore`（持久化源）
- **短期会话记忆（Short-Term）**：V1 由 `DatabaseMemoryStore` 基于 PostgreSQL `sessions` / `session_messages` 实现，保留完整 `role`、`content`、`tool_calls`、`tool_call_id` 与 `trace_id`。
- **长期跨会话记忆（Long-Term）**：已预留 `recall_long_term` 与 `record_long_term` 异步接口，支持后续按租户/用户维度接入 `pgvector` 记忆库、Mem0 或文件原生记忆（ReMe 思路），通过后台异步 Worker 提炼事实，绝不阻塞在线对话。

### 5.2 `ContextManager` & `ContextPolicy`（推理窗口治理）
借鉴 AgentScope 2.0 的上下文治理理念，通过 `ContextPolicy` 精细控制每次送入 LLM 的 Token 窗口：

| 参数 | 默认值 | 作用说明 |
| :--- | :--- | :--- |
| `context_window_tokens` | `128,000` | 目标模型上下文上限 |
| `trigger_ratio` | `0.75` | 历史消息超过该比例时触发裁剪或摘要压缩 |
| `reserve_ratio` | `0.25` | 压缩时强制保留近期完整消息的比例 |
| `max_tool_result_chars` | `16,000` | 单次工具返回超过该长度自动截断并附带省略提示，防止单次网页/文档工具撑爆上下文 |
| `preserve_tool_call_pairs` | `True` | 裁剪或切分历史时，保证 `assistant(tool_calls)` 与对应 `tool(tool_call_id)` 成对保留或成对移除，避免触发模型 API 400 协议错误 |

---

## 6. Model Gateway（模型网关）

[`runtime/model_gateway.py`](../backend/app/modules/runtime/model_gateway.py) 屏蔽不同模型厂商差异并提供高可用容灾：

1. **统一协议**：基于 OpenAI Chat Completions 流式协议（附带 `stream_options: {"include_usage": true}` 获取精确 Token 计数），兼容 OpenAI、DeepSeek、Qwen、vLLM、OneAPI/NewAPI 等所有主流通道。
2. **凭证安全**：供应商 API Key 在数据库中使用 AES-256-GCM 加密存储，仅在网关构造请求头前于内存中解密。
3. **重试 + 多模型 Fallback**：
   - 支持为每个 Agent 配置主模型 + `fallback_models` 备选链；
   - 遇到上游 `429 / 5xx / 网络超时` 时先做指数退避重试，失败后自动无缝切换下一个备用 Provider/模型。
4. **对外 OpenAI 兼容入口**：`POST /api/v1/runtime/openai/chat/completions` 支持通过 `model="<agent_id>"` 或 `"<agent_id>@<release_id>"` 直接用官方 OpenAI SDK 调用 Athena Agent。

---

## 7. Tool & MCP Gateway（工具网关）

[`runtime/tool_gateway.py`](../backend/app/modules/runtime/tool_gateway.py) 将三类 Agent 资产统一封装为标准 Function Calling 工具并安全调度：

| 工具来源 | 暴露方式 | 关键设计 |
| :--- | :--- | :--- |
| **Skills** | `load_skill(slug)` | **Progressive Disclosure**：System Prompt 仅注入轻量目录（`slug + description`），LLM 仅在需要时按需加载完整 `instructions_md`，大幅节省 Token |
| **知识库 (RAG)** | `search_knowledge(query, top_k)` | 强制绑定 `tenant_id` 与挂载的 `kb_ids`，执行向量余弦 + 词法打分 + RRF 混合检索 |
| **Remote MCP** | 动态发现的 `tools/list` 工具 | 支持同名冲突自动加服务前缀隔离；请求时解密租户级 `auth_headers` 通过 JSON-RPC 2.0 `tools/call` 调用 |

### 高并发与稳定性保护
- **并发执行**：当 LLM 在单步返回多个 `tool_calls` 时，使用 `asyncio.gather` 并发调度，整体耗时等于最慢工具而非串行叠加。
- **独立超时**：每个工具调用受 `asyncio.wait_for` 独立超时保护（MCP 按 `server.timeout_ms` 精确控制）。
- **熔断器（`CircuitBreaker`）**：按 `mcp:{server_id}` 统计连续失败次数，达到阈值（默认 3 次）后开启熔断窗口（默认 30s），期间直接快速失败返回结构化 JSON 错误给 LLM，让模型优雅降级回复，防止故障外部服务拖垮 Runtime 连接池。

---

## 8. 流量治理与可观测性集成

- **租户级限流（[`core/rate_limit.py`](../backend/app/core/rate_limit.py)）**：生产推理接口挂载原子 Redis Lua 令牌桶限流器，超限时返回 `HTTP 429 Too Many Requests` 与标准 `Retry-After` 响应头。
- **全链路 Span 埋点**：每次对话自动生成唯一 `trace_id`，记录 `TTFT`、`total_latency_ms`、累计 `prompt_tokens / completion_tokens` 及每步 `llm` / `skill` / `rag` / `tool` Span。
- **PII 自动脱敏（[`observability/pii.py`](../backend/app/modules/observability/pii.py)）**：落盘前自动遮蔽邮箱、API Key（`sk-*` / `ath_*`）与手机号。
- **异步微批落盘（[`workers/runner.py`](../backend/app/workers/runner.py)）**：高并发场景下通过 Redis Streams（`athena:stream:traces`）将 Trace 交由独立 Worker 按 100 条/批单事务写入 PostgreSQL，彻底隔离观测写入与在线对话延迟。
