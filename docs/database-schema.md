# Athena 核心数据库 Schema 设计

数据库引擎：**PostgreSQL 16 + `pgvector` 扩展**。

> **多租户隔离铁律**：除系统级字典表外，所有业务表必须包含 `tenant_id UUID NOT NULL`，并在联合索引中将 `tenant_id` 作为前导列，确保查询性能并为 V2 开启 PostgreSQL RLS（Row-Level Security）做好准备。

---

## 1. 核心实体关系图（ER）

```mermaid
erDiagram
    tenants ||--o{ users : "has (V1 1:1)"
    tenants ||--o{ api_keys : "owns"
    tenants ||--o{ model_providers : "configures"
    tenants ||--o{ agents : "owns"
    agents ||--o{ agent_prompt_versions : "versions"
    agents ||--o{ agent_releases : "publishes"
    tenants ||--o{ skills : "owns"
    tenants ||--o{ knowledge_bases : "owns"
    knowledge_bases ||--o{ knowledge_documents : "contains"
    knowledge_documents ||--o{ knowledge_chunks : "splits into"
    tenants ||--o{ mcp_servers : "registers"
    tenants ||--o{ sessions : "has"
    sessions ||--o{ session_messages : "contains"
    tenants ||--o{ eval_datasets : "owns"
    eval_datasets ||--o{ eval_cases : "contains"
    eval_datasets ||--o{ eval_runs : "evaluated by"
    tenants ||--o{ traces : "records"
    traces ||--o{ trace_spans : "contains"
```

---

## 2. 分模块表结构设计

### 2.1 认证与租户模块（`auth`）

| 表名 | 核心字段 | 说明 |
| :--- | :--- | :--- |
| `tenants` | `id (UUID PK)`, `name`, `status`, `quota_config (JSONB)`, `created_at` | V1 注册用户时自动创建 1:1 个人租户 |
| `users` | `id (UUID PK)`, `tenant_id (FK)`, `email (UNIQUE)`, `password_hash`, `display_name`, `is_active`, `created_at` | V1 简易登录用户表 |
| `api_keys` | `id (UUID PK)`, `tenant_id (FK)`, `user_id (FK)`, `name`, `key_prefix`, `key_hash (UNIQUE)`, `scopes (JSONB)`, `expires_at`, `last_used_at` | 用于业务方调用 Runtime API |

### 2.2 Agent 配置模块（`agent_config`）

| 表名 | 核心字段 | 说明 |
| :--- | :--- | :--- |
| `model_providers` | `id (UUID PK)`, `tenant_id`, `name`, `provider_type` (`openai`/`anthropic`/`deepseek`/`openai_compatible`), `base_url`, `encrypted_api_key`, `default_models (JSONB)`, `rate_limit_rpm`, `rate_limit_tpm`, `is_active` | 租户级模型供应商配置，API Key 使用 AES-GCM 加密存储 |
| `agents` | `id (UUID PK)`, `tenant_id`, `name`, `description`, `draft_config (JSONB)`, `active_release_id (UUID NULL)`, `status`, `created_at`, `updated_at` | Agent 主实体；`draft_config` 保存当前草稿（模型参数、挂载的 Skill/KB/MCP ID、ReAct `max_steps` 等） |
| `agent_prompt_versions` | `id (UUID PK)`, `tenant_id`, `agent_id (FK)`, `version_num (INT)`, `system_prompt (TEXT)`, `variables_schema (JSONB)`, `commit_message`, `created_by`, `created_at` | Prompt 不可变版本历史，支持 Diff 与回滚 |
| `agent_releases` | `id (UUID PK)`, `tenant_id`, `agent_id (FK)`, `release_version (TEXT)`, `snapshot (JSONB)`, `is_active (BOOL)`, `published_by`, `published_at` | 不可变发布快照（完整凝固 Prompt、模型与 Fallback 链、绑定的资产配置），供 Runtime 高速缓存读取 |

### 2.3 Agent 资产模块（`assets`）

| 表名 | 核心字段 | 说明 |
| :--- | :--- | :--- |
| `skills` | `id (UUID PK)`, `tenant_id`, `name`, `slug`, `description`, `instructions_md (TEXT)`, `resources (JSONB)`, `version`, `is_enabled`, `updated_at` | 标准化 Skill 资产；`description` 用于运行时轻量注入，`instructions_md` 按需加载 |
| `knowledge_bases` | `id (UUID PK)`, `tenant_id`, `name`, `description`, `embedding_model`, `chunk_size`, `chunk_overlap`, `retrieval_config (JSONB)`, `created_at` | 知识库元数据与默认切分/检索配置 |
| `knowledge_documents` | `id (UUID PK)`, `tenant_id`, `kb_id (FK)`, `filename`, `storage_uri`, `content_hash`, `status` (`pending`/`indexing`/`ready`/`failed`), `error_message`, `chunk_count`, `metadata (JSONB)` | 文档状态追踪与去重 |
| `knowledge_chunks` | `id (UUID PK)`, `tenant_id`, `kb_id (FK)`, `document_id (FK)`, `chunk_index`, `content (TEXT)`, `content_tsv (TSVECTOR)`, `embedding (VECTOR(1536))`, `metadata (JSONB)` | 同时支持 `pgvector` HNSW 向量索引与 `GIN(content_tsv)` 全文索引，实现混合检索 |
| `mcp_servers` | `id (UUID PK)`, `tenant_id`, `name`, `transport` (`streamable_http`/`sse`), `endpoint_url`, `encrypted_auth_config`, `cached_tools (JSONB)`, `timeout_ms`, `is_enabled`, `last_synced_at` | Remote MCP 服务注册、凭证加密托管与工具 Schema 缓存 |

### 2.4 运行底座会话模块（`runtime`）

| 表名 | 核心字段 | 说明 |
| :--- | :--- | :--- |
| `sessions` | `id (UUID PK)`, `tenant_id`, `agent_id`, `release_id`, `external_user_id`, `title`, `summary (TEXT)`, `metadata (JSONB)`, `created_at`, `updated_at` | 对话会话表；`summary` 用于长对话上下文压缩 |
| `session_messages` | `id (UUID PK)`, `tenant_id`, `session_id (FK)`, `trace_id (UUID)`, `role` (`user`/`assistant`/`tool`), `content (TEXT)`, `tool_calls (JSONB)`, `tool_call_id`, `created_at` | 持久化对话消息历史 |

### 2.5 评测模块（`evaluation`）

| 表名 | 核心字段 | 说明 |
| :--- | :--- | :--- |
| `eval_datasets` | `id (UUID PK)`, `tenant_id`, `name`, `description`, `created_at` | 评测数据集 |
| `eval_cases` | `id (UUID PK)`, `tenant_id`, `dataset_id (FK)`, `input (JSONB)`, `expected_output (JSONB)`, `expected_tools (JSONB)`, `source_trace_id (UUID NULL)`, `tags (JSONB)` | 单条评测用例，支持记录来源 Trace ID |
| `eval_runs` | `id (UUID PK)`, `tenant_id`, `dataset_id (FK)`, `agent_id`, `release_id`, `evaluator_configs (JSONB)`, `status` (`queued`/`running`/`completed`/`failed`), `summary_metrics (JSONB)`, `started_at`, `finished_at` | 批量评测任务主表 |
| `eval_run_results` | `id (UUID PK)`, `tenant_id`, `run_id (FK)`, `case_id (FK)`, `trace_id (UUID)`, `actual_output (JSONB)`, `scores (JSONB)`, `latency_ms`, `total_tokens`, `error` | 单条用例评测结果与打分明细 |

### 2.6 可观测性模块（`observability`）

| 表名 | 核心字段 | 说明 |
| :--- | :--- | :--- |
| `traces` | `id (UUID PK)`, `tenant_id`, `agent_id`, `release_id`, `session_id`, `source` (`api`/`playground`/`eval`), `status` (`ok`/`error`), `ttft_ms`, `total_latency_ms`, `prompt_tokens`, `completion_tokens`, `estimated_cost_usd`, `input_preview`, `output_preview`, `created_at` | 建议按 `created_at` 按月分区（PostgreSQL Partitioning），便于海量日志归档清理 |
| `trace_spans` | `id (UUID PK)`, `tenant_id`, `trace_id (FK)`, `parent_span_id`, `span_type` (`llm`/`tool`/`rag`/`skill`/`agent_step`), `name`, `status`, `latency_ms`, `attributes (JSONB)`, `input_data (JSONB)`, `output_data (JSONB)`, `started_at`, `ended_at` | 树状 Span 明细，字段语义对齐 OpenTelemetry GenAI 规范 |

---

## 3. 关键索引策略

- 所有业务表建立 `(tenant_id, created_at DESC)` 复合索引，保障列表分页与租户隔离查询。
- `knowledge_chunks` 建立：
  - `USING hnsw (embedding vector_cosine_ops)` 向量索引
  - `USING gin (content_tsv)` 全文检索索引
  - `(tenant_id, kb_id)` B-Tree 索引用于强隔离过滤
- `traces` 建立 `(tenant_id, agent_id, created_at DESC)` 与 `(tenant_id, status, created_at DESC)` 复合索引，支撑监控大盘聚合查询。
