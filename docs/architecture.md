# Athena 架构设计文档

本文档描述 Athena Agent 平台的总体架构、模块边界、高并发与高可用实现方式，以及从 V1 极简部署到企业级大规模集群的演进路径。

---

## 1. 核心架构选型

基于以下四项已确认的技术决策：

1. **全 Python 异步后端**：`Python 3.12 + FastAPI + asyncio + SQLAlchemy 2.0 (asyncpg)`，统一控制面、运行底座、RAG 与评测栈，最大化复用 AI/MCP/评测生态。
2. **极简中间件（仅 2 个外部依赖）**：
   - **PostgreSQL 16 + pgvector**：承担业务元数据、向量检索（RAG）、全文检索（`tsvector`）与 V1 阶段可观测性 Trace/Span 存储。
   - **Redis 7**：承担配置快照缓存、会话热状态、分布式令牌桶限流（RPM/TPM），以及基于 **Redis Streams** 的轻量级异步任务队列。
3. **聚焦 ReAct 运行底座**：V1 专注打造高稳定、低延迟的自主推理循环（Prompt + Model + Skills + RAG + MCP Tools），不引入过重的可视化 Workflow 编排器。
4. **模块化单体（Modular Monolith）**：代码库按领域严格分层（Control Plane 与 Data Plane 逻辑隔离），单进程可开发调试，生产可按路由或入口将 `API/控制面`、`Runtime/数据面`、`Async Workers` 独立扩缩容部署。

---

## 2. 系统总体架构

```mermaid
flowchart TB
    subgraph Client["客户端层"]
        Web["Web 控制台"]
        BizApp["业务系统 / SDK (OpenAI 兼容 & SSE)"]
    end

    subgraph APIProcess["Athena API 集群 (FastAPI 无状态水平扩展)"]
        MW["全局中间件 (JWT/API Key 鉴权 -> TenantContext -> 限流)"]
        subgraph CP["控制面路由"]
            Auth["auth (简易登录/租户)"]
            Cfg["agent_config (Prompt/模型/测试/发布)"]
            Assets["assets (Skills/知识库/MCP)"]
            Eval["evaluation (数据集/评测管理)"]
            Obs["observability (Trace/指标查询)"]
        end
        subgraph DP["数据面路由 (Runtime)"]
            ReAct["ReAct 执行引擎 (SSE 流式/Checkpoint)"]
            ModelGW["LLM 模型网关 (多厂商/Fallback/TPM限流)"]
            ToolGW["Tool & MCP 网关 (并发调用/超时/熔断)"]
        end
    end

    subgraph WorkerProcess["Athena Async Workers (独立部署/按需扩容)"]
        W_RAG["知识库解析与向量化 Worker"]
        W_Eval["离线批量评测 Worker"]
        W_Trace["Trace 异步批写入 Worker"]
    end

    subgraph MinimalInfra["极简基础设施层"]
        PG["PostgreSQL 16 + pgvector (元数据 / 向量 / V1 Trace)"]
        Redis["Redis 7 (缓存 / 限流 / 会话状态 / Redis Streams)"]
        FS["文件存储 (V1 本地目录 -> V2 S3/MinIO)"]
    end

    Web --> MW
    BizApp --> MW
    MW --> CP
    MW --> DP

    ReAct --> ModelGW
    ReAct --> ToolGW
    ReAct --> PG
    ReAct --> Redis

    CP --> PG
    CP --> Redis
    Assets --> FS

    Redis -- "Redis Streams" --> W_RAG
    Redis -- "Redis Streams" --> W_Eval
    Redis -- "Redis Streams" --> W_Trace

    W_RAG --> PG
    W_RAG --> FS
    W_Eval --> ReAct
    W_Eval --> PG
    W_Trace --> PG
```

---

## 3. ReAct 运行底座设计

### 3.1 执行生命周期

1. **请求校验与上下文注入**：鉴权中间件解析 JWT 或 API Key，生成不可变的 `TenantContext(tenant_id, user_id)`。
2. **加载不可变配置**：
   - 线上接口优先从 Redis 缓存读取 `agent_releases` 快照（Miss 时回源 PostgreSQL）。
   - Playground 调试接口读取当前草稿配置。
3. **上下文装配**：
   - 渲染 System Prompt 模板与变量。
   - 注入已挂载 **Skills** 的轻量级元信息目录（Progressive Disclosure，按需调用内置 `load_skill` 工具加载完整指令）。
   - 若开启自动 RAG，检索 `knowledge_chunks` 并将召回片段注入上下文。
   - 加载已绑定的 **MCP Tools** 列表与 JSON Schema。
   - 从 Redis / PostgreSQL 加载最近 N 轮会话历史。
4. **ReAct 主循环**（受 `max_steps` 与 `timeout_seconds` 双重约束）：
   - 调用 `ModelGateway.stream_chat()`，通过 SSE 实时推送 `token` 与 `thinking` 事件。
   - 若模型返回 `tool_calls`，通过 `ToolGateway.execute_batch()` 并发执行（支持 `asyncio.gather`），每个工具独立超时与异常隔离。
   - 将工具结果追加至消息序列，推送 `tool_call_result` 事件，并向 Redis 写入当前步骤的 Checkpoint。
   - 循环直至模型产出最终回复或触发步数/超时上限。
5. **异步收尾**：更新会话记忆，将本次运行的完整 Trace/Span 批次写入 Redis Stream（`stream:traces`），由后台 Worker 批量落库，绝不阻塞主请求返回。

### 3.2 可插拔引擎、上下文管理与记忆抽象

为避免平台被单一 Agent 框架锁定，运行底座在代码层严格定义了三组 `Protocol` 抽象：

- **`AgentEngine`（`runtime/engine.py`）**：统一输入 `AgentRunRequest`（携带 `TenantContext` 与 `release_snapshot`）、统一输出 `AsyncIterator[RuntimeEvent]`。V1 可先用轻量自研 `NativeReActEngine` 快速跑通，后续可按需以插件形式接入 **AgentScope 2.0** 或 **LangGraph**，无需改动控制面、API 协议或数据库表结构。
- **`ContextManager`（`runtime/memory.py`）**：负责推理时的上下文窗口治理——按 `trigger_ratio` 触发早期消息结构化压缩（保持 `tool_call / tool_result` 配对完整）、限制超大工具输出截断（`max_tool_result_chars`）以及 Token 预算控制。
- **`MemoryStore`（`runtime/memory.py`）**：将**短期会话记忆**（PostgreSQL + Redis）与**长期跨会话记忆**（V1 `pgvector`，未来可扩展 Mem0 / ReMe 等）解耦，保证多租户隔离与无状态水平扩展。

---

## 4. 多租户演进设计（V1 -> V2）

| 阶段 | 认证与租户模型 | 数据隔离机制 |
| :--- | :--- | :--- |
| **V1（当前）** | 简易邮箱/密码登录；用户注册时自动创建 1:1 默认 `tenant_id`（个人空间）；支持签发租户级 API Key | 全表强制包含 `tenant_id` 字段；服务层通过 `TenantContext` 统一透传，所有查询/写入必须显式绑定 `tenant_id` |
| **V2（演进）** | 引入 Organization / Workspace 多对多关系、成员邀请、RBAC 角色与 SSO/OIDC | 开启 PostgreSQL Row-Level Security（RLS）作为数据库层强制兜底；引入租户级配额表与计费账单 |

---

## 5. 高并发与高可用保障

### 5.1 高并发
- **全异步事件循环**：使用 `FastAPI + uvicorn + asyncpg + httpx.AsyncClient`（共享连接池），无阻塞 I/O，单实例可承载高并发 SSE 长连接。
- **热点配置缓存**：Agent Release 快照、MCP Tool Schema、API Key 校验结果缓存于 Redis，显著降低 PostgreSQL 读压力。
- **异步削峰**：文档切片向量化、大批量评测、可观测性 Trace 落盘全部走 Redis Streams Consumer Group，实现生产消费解耦与水平扩容。
- **多级令牌桶限流**：基于 Redis Lua 脚本实现 `Tenant QPS` 与 `Provider RPM/TPM` 双层限流。

### 5.2 高可用
- **Model Gateway 自动容灾**：每个 Agent 模型配置支持主备 Fallback 列表，遇到上游 `429 / 5xx / timeout` 自动指数退避重试或无缝切换备用模型。
- **工具调用熔断与隔离**：单个 MCP Server 连续失败达到阈值后触发短时熔断（Circuit Breaker），返回结构化错误信息交由 LLM 优雅降级处理，避免拖垮整个 Runtime。
- **流量隔离**：生产部署时通过不同进程/Deployment 运行 `API（在线推理）` 与 `Workers（离线评测/RAG）`，避免离线任务抢占在线 CPU 与数据库连接池。

---

## 6. 基础设施平滑演进路径

当平台规模从 V1 成长为超大规模时，仅需替换底层存储适配器，无需改动上层业务接口：

| 能力 | V1 极简方案 | 大规模演进方案 | 抽象边界 |
| :--- | :--- | :--- | :--- |
| 向量检索 | PostgreSQL `pgvector` | Qdrant / Milvus | `VectorStore` Protocol |
| 异步队列 | Redis Streams | Kafka / NATS JetStream | `TaskQueue` Protocol |
| 可观测存储 | PostgreSQL 分区表 | ClickHouse + OTel Collector | `TraceSink` Protocol |
| 文件存储 | 本地文件系统 | S3 / MinIO / OSS | `BlobStorage` Protocol |
| 沙箱执行 | 受限工具调用（Remote MCP 优先） | 容器 / gVisor / Kata 沙箱 | `SandboxExecutor` Protocol |
