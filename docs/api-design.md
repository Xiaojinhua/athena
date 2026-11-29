# Athena API 与流式协议设计

所有业务接口统一挂载于 `/api/v1` 前缀下，遵循 RESTful 风格；对话推理接口支持 **SSE（Server-Sent Events）** 流式输出，并提供 OpenAI 兼容入口。

---

## 1. 认证与通用约定

- **控制台请求**：`Authorization: Bearer <JWT>`
- **业务调用 / SDK 请求**：`Authorization: Bearer ath_<API_KEY>`
- **错误响应格式**：
```json
{
  "error": {
    "code": "RATE_LIMIT_EXCEEDED",
    "message": "Tenant QPS limit exceeded",
    "request_id": "req_01J..."
  }
}
```

---

## 2. 核心接口清单

### 2.1 认证与租户 (`/api/v1/auth`)
- `POST /api/v1/auth/register` — 用户注册（自动创建默认 `tenant_id`）
- `POST /api/v1/auth/login` — 邮箱密码登录，签发 JWT
- `GET /api/v1/auth/me` — 获取当前用户与租户信息
- `GET /api/v1/auth/api-keys` — 列出 API Keys
- `POST /api/v1/auth/api-keys` — 创建 API Key（仅创建时返回明文）
- `DELETE /api/v1/auth/api-keys/{key_id}` — 吊销 API Key

### 2.2 Agent 配置 (`/api/v1/agents` & `/api/v1/model-providers`)
- `GET/POST /api/v1/model-providers` — 模型供应商列表与新增（加密存储 API Key）
- `PATCH/DELETE /api/v1/model-providers/{provider_id}` — 更新或删除模型供应商
- `GET/POST /api/v1/agents` — Agent 列表与创建
- `GET/PATCH/DELETE /api/v1/agents/{agent_id}` — 获取/更新草稿配置（模型、参数、绑定的资产）
- `GET/POST /api/v1/agents/{agent_id}/prompts` — Prompt 版本历史与保存新版本
- `POST /api/v1/agents/{agent_id}/releases` — 发布新版本（生成不可变 Snapshot）
- `GET /api/v1/agents/{agent_id}/releases` — 查看发布历史
- `POST /api/v1/agents/{agent_id}/playground/chat` — 在线调试接口（SSE 流式，支持指定草稿配置或对比多模型）

### 2.3 Agent 资产 (`/api/v1/assets`)
- **Skills**
  - `GET/POST /api/v1/assets/skills` — Skill 列表与创建
  - `GET/PATCH/DELETE /api/v1/assets/skills/{skill_id}` — Skill 详情与更新
- **知识库 (Knowledge Base)**
  - `GET/POST /api/v1/assets/knowledge-bases` — 知识库列表与创建
  - `POST /api/v1/assets/knowledge-bases/{kb_id}/documents` — 上传文档（写入对象存储并投递 Redis Stream 异步切片向量化）
  - `GET /api/v1/assets/knowledge-bases/{kb_id}/documents` — 查询文档索引状态
  - `POST /api/v1/assets/knowledge-bases/{kb_id}/retrieve` — 检索调试（测试混合检索召回效果）
- **MCP 管理**
  - `GET/POST /api/v1/assets/mcp-servers` — 注册 Remote MCP Server
  - `POST /api/v1/assets/mcp-servers/{server_id}/sync` — 触发工具自动发现（`tools/list`）并刷新缓存
  - `PATCH/DELETE /api/v1/assets/mcp-servers/{server_id}` — 更新凭证/超时或删除

### 2.4 运行底座 (`/api/v1/runtime`)
- `POST /api/v1/runtime/agents/{agent_id}/chat` — 线上推理接口（支持 `stream: true/false`，默认走活跃 Release 快照）
- `POST /api/v1/runtime/openai/chat/completions` — OpenAI 兼容协议入口（通过 `model` 字段传入 `agent_id` 或 `agent_id@release`）
- `GET /api/v1/runtime/sessions/{session_id}/messages` — 查询会话历史消息

### 2.5 评测模块 (`/api/v1/eval`)
- `GET/POST /api/v1/eval/datasets` — 评测数据集管理
- `GET/POST /api/v1/eval/datasets/{dataset_id}/cases` — 评测用例管理（支持传入 `source_trace_id` 一键从线上 Trace 回流）
- `POST /api/v1/eval/runs` — 发起离线批量评测任务（投递 Redis Stream 异步执行）
- `GET /api/v1/eval/runs/{run_id}` — 查询评测进度、汇总指标与逐条打分详情
- `GET /api/v1/eval/runs/compare?run_ids=a,b` — 多版本评测结果横向对比

### 2.6 可观测性模块 (`/api/v1/observability`)
- `GET /api/v1/observability/traces` — 按时间、Agent、状态、Session 筛选 Trace 列表
- `GET /api/v1/observability/traces/{trace_id}` — 获取完整树状 Span 详情
- `GET /api/v1/observability/metrics/overview` — 聚合指标（QPS、TTFT、P95/P99、Token 消耗、费用、错误率）

---

## 3. Runtime SSE 流式事件协议

当调用 `/chat` 且 `stream: true` 时，服务端返回 `Content-Type: text/event-stream`，按顺序推送以下结构化事件：

```text
event: meta
data: {"trace_id": "tr_...", "session_id": "sess_...", "release_version": "v1.2.0"}

event: step_start
data: {"step": 1}

event: tool_call_start
data: {"call_id": "call_1", "source": "mcp", "tool_name": "search_orders", "arguments": {"order_id": "10086"}}

event: tool_call_result
data: {"call_id": "call_1", "status": "ok", "latency_ms": 142, "result_preview": "{\"status\": \"shipped\"}"}

event: token
data: {"delta": "您的订单 10086 已发货"}

event: done
data: {"trace_id": "tr_...", "usage": {"prompt_tokens": 820, "completion_tokens": 45, "total_tokens": 865}, "ttft_ms": 380, "total_latency_ms": 1240}
```

若发生不可恢复异常，推送 `event: error` 后优雅关闭连接：

```text
event: error
data: {"code": "RUNTIME_MAX_STEPS_EXCEEDED", "message": "Agent reached max_steps=12", "trace_id": "tr_..."}
```
