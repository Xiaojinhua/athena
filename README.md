# Athena Agent Platform

Athena 是一个面向 **多租户、高并发、高可用** 演进的企业级 AI Agent 平台。

V1 阶段采用**全 Python 异步架构（FastAPI + asyncio）**、**极简中间件（PostgreSQL + pgvector + Redis）** 与 **ReAct 运行底座**，以模块化单体（Modular Monolith）形态快速跑通核心闭环，并在数据模型、流量治理与无状态执行引擎层面预留完整的微服务拆分与企业级多租户扩展能力。

---

## 核心模块

| 模块 | 职责说明 |
| :--- | :--- |
| **认证与租户 (`auth`)** | V1 简易用户登录（JWT + API Key），自动绑定 1:1 默认 `tenant_id`，全链路强制透传租户上下文 |
| **Agent 配置 (`agent_config`)** | Prompt 模板与版本管理、多模型厂商配置与 Fallback、资产绑定、Playground 在线调试、不可变 Release 发布 |
| **Agent 资产 (`assets`)** | **Skills**（标准化技能包与按需加载）、**知识库**（文档异步解析 + `pgvector` 混合检索）、**MCP**（Remote HTTP/SSE 接入与工具治理） |
| **运行底座 (`runtime`)** | 无状态 ReAct 执行引擎、统一 SSE 流式事件协议、LLM 模型网关（路由/重试/TPM 限流）、Tool & MCP 网关、会话记忆与 Checkpoint |
| **评测模块 (`evaluation`)** | 评测数据集（支持线上 Trace 一键回流）、规则评估 + LLM-as-a-Judge、异步批量对比评测 |
| **可观测性 (`observability`)** | OpenTelemetry 语义对齐的 `Session -> Trace -> Span` 追踪、TTFT/P99/Token 成本监控与异步无侵入落盘 |

---

## 目录结构

```text
athena/
├── README.md
├── pyproject.toml                  # Python 3.12 依赖与工具链配置
├── docker-compose.yml              # 极简本地基础设施 (PostgreSQL+pgvector, Redis)
├── .env.example                    # 环境变量模板
├── docs/                           # 架构与设计文档
│   ├── architecture.md             # 总体架构、高并发高可用与演进设计
│   ├── database-schema.md          # 核心数据库表结构与多租户隔离规范
│   ├── api-design.md               # REST API 与 SSE 流式事件协议规范
│   └── roadmap.md                  # 分阶段实施路线图
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI 应用入口
│   │   ├── core/                   # 配置、DB、Redis、租户上下文、安全工具
│   │   ├── modules/                # 领域模块（控制面 + 数据面逻辑隔离）
│   │   │   ├── auth/               # 简易用户登录、API Key、租户模型
│   │   │   ├── agent_config/       # Prompt、模型、Playground、Release
│   │   │   ├── assets/             # skills / knowledge (RAG) / mcp
│   │   │   ├── runtime/            # ReAct 引擎、LLM 网关、Tool 网关、记忆
│   │   │   ├── evaluation/         # 数据集、评估器、批量评测任务
│   │   │   └── observability/      # Trace 采集、指标聚合、查询服务
│   │   └── workers/                # Redis Streams 异步消费集群入口
│   ├── migrations/                 # Alembic 数据库迁移目录
│   └── tests/                      # Pytest 自动化测试
└── frontend/                       # Web 控制台目录占位 (规划 Next.js + TS)
```

---

## 快速开始（本地开发）

### 1. 启动基础设施

```bash
cp .env.example .env
docker compose up -d
```

该命令仅启动两个极简核心中间件：
- **PostgreSQL 16 + pgvector**（业务元数据、向量检索、V1 Trace 存储）
- **Redis 7**（缓存、分布式限流、会话热状态、Redis Streams 异步任务队列）

### 2. 安装 Python 依赖并启动 API 服务

推荐使用 `uv` 或 Python 3.12 虚拟环境：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

uvicorn app.main:app --app-dir backend --reload --host 0.0.0.0 --port 8000
```

访问健康检查与交互式 API 文档：
- Healthcheck: `http://localhost:8000/healthz`
- Swagger UI: `http://localhost:8000/docs`

### 3. 启动异步 Worker（文档索引 / 批量评测 / Trace 落盘）

```bash
python -m app.workers.runner
```

---

## 文档索引

- [架构设计文档](docs/architecture.md)
- [Agent Runtime 核心设计文档](docs/runtime-design.md)
- [数据库 Schema 设计](docs/database-schema.md)
- [API 与流式协议设计](docs/api-design.md)
- [分阶段实施路线图](docs/roadmap.md)
