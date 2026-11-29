# Athena Web Console (Next.js + TypeScript)

基于 **Next.js 15 + React 19 + TypeScript + Tailwind CSS v4** 构建的 Athena 平台控制台，支持：
- 登录 / 注册（自动关联个人 `tenant_id` 工作空间）
- 监控大盘（总请求数、错误率、P95 延迟、Token 消耗）
- Agent 管理与 **SSE 流式 Playground**（实时展示 Token 流与 Tool Call 事件）
- 资产中心（Skills、知识库、Remote MCP Servers）
- 可观测性 Trace 列表（已自动 PII 脱敏）

## 本地启动

```bash
cd frontend
npm install
NEXT_PUBLIC_API_BASE=http://localhost:8000/api/v1 npm run dev
```
