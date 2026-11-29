# Athena 分阶段实施路线图（Roadmap）

本路线图基于「全 Python + 极简中间件（PostgreSQL/pgvector + Redis）+ ReAct 底座」策略制定，每个阶段均产出可运行、可验证的里程碑。

---

## Phase 1：MVP 最小可用闭环（预计 2~3 周）

**目标**：跑通「登录 → 配置 Agent → Playground 调试 → 发布 → API 流式调用 → 查看 Trace」完整主链路。

- [ ] **工程与数据底座**
  - 完成 Alembic 迁移配置与核心表初始化（`tenants`, `users`, `api_keys`, `model_providers`, `agents`, `agent_prompt_versions`, `agent_releases`, `sessions`, `session_messages`, `traces`, `trace_spans`）
  - 实现 `TenantContext` 中间件、JWT 登录与 API Key 鉴权
- [ ] **Agent 配置中心**
  - 模型供应商 CRUD（API Key AES-GCM 加密存储）
  - Agent 草稿配置、Prompt 版本管理与不可变 Release 发布（带 Redis 缓存）
- [ ] **基础 ReAct Runtime & Model Gateway**
  - 实现 OpenAI 兼容协议的异步流式 Model Gateway（支持重试与主备 Fallback）
  - 实现基础 ReAct 循环与 SSE 流式事件协议
  - 实现会话历史加载与持久化
- [ ] **基础可观测性**
  - 实现异步 Trace/Span 采集，通过 Redis Streams 批量落盘 PostgreSQL
  - 提供 Trace 列表与详情查询 API

---

## Phase 2：Agent 资产中心与工具生态（预计 2~3 周）

**目标**：让 ReAct Agent 具备知识检索（RAG）、外部工具调用（MCP）与技能复用（Skills）能力。

- [ ] **MCP 管理与 Tool Gateway**
  - 实现 Remote MCP（Streamable HTTP / SSE）注册、凭证加密与 `tools/list` 自动发现缓存
  - 实现并发 Tool 执行、单工具超时与熔断器（Circuit Breaker）
- [ ] **知识库（RAG）流水线**
  - 实现文档上传、Redis Streams 异步解析/切分/Embedding 与 `pgvector` 入库
  - 实现混合检索（Vector + `tsvector` BM25 + RRF 融合）并作为内置工具挂载至 Runtime
- [ ] **Skills 资产管理**
  - 实现标准化 Skill CRUD 与运行时 Progressive Disclosure（按需加载 `load_skill` 内置工具）

---

## Phase 3：评测闭环与可观测性深化（预计 2 周）

**目标**：建立数据驱动的 Prompt/模型迭代与线上质量监控体系。

- [ ] **评测中心**
  - 实现评测数据集与用例管理，支持从线上 Trace / Playground 一键回流 Bad Case
  - 实现规则评估器（JSON 校验、工具命中率、延迟阈值）与 LLM-as-a-Judge 评估器
  - 实现基于 Redis Streams 的异步批量评测 Worker 与多版本横向对比接口
- [ ] **可观测性指标大盘**
  - 聚合 TTFT、P95/P99、Token 消耗、费用估算、工具错误率等核心指标 API
  - 增加输入输出敏感信息（PII）脱敏钩子

---

## Phase 4：高并发压测、安全沙箱与完整多租户（持续演进）

**目标**：面向生产大规模流量与企业级多团队协作进行加固。

- [ ] **高并发与高可用加固**
  - 完善 Redis Lua 分布式限流（租户 QPS + Provider RPM/TPM）
  - 使用 Locust / k6 进行高并发 SSE 长连接压测与连接池调优
  - 将在线 API 与异步 Worker 拆分为独立 K8s Deployment 并配置 HPA
- [ ] **完整多租户升级**
  - 扩展 Organization / Workspace 与 RBAC 权限体系
  - 启用 PostgreSQL Row-Level Security（RLS）
- [ ] **存储按需升级（可选）**
  - 通过存储适配器将向量库升级至 Qdrant、Trace 存储升级至 ClickHouse、队列升级至 Kafka/NATS
