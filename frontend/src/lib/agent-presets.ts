/** Presets, prompt snippets, variable extraction, and config normalization helpers. */

import type { AgentDraftConfig, FallbackModelTarget, PromptVariableSpec } from "@/lib/api";

export interface ProviderPreset {
  id: string;
  label: string;
  provider_type: string;
  base_url: string;
  default_models: string[];
  description: string;
}

export const PROVIDER_PRESETS: ProviderPreset[] = [
  {
    id: "openai",
    label: "OpenAI",
    provider_type: "openai_compatible",
    base_url: "https://api.openai.com/v1",
    default_models: ["gpt-4o-mini", "gpt-4o", "o3-mini"],
    description: "OpenAI 官方接口",
  },
  {
    id: "deepseek",
    label: "DeepSeek",
    provider_type: "openai_compatible",
    base_url: "https://api.deepseek.com/v1",
    default_models: ["deepseek-chat", "deepseek-reasoner"],
    description: "高性价比通用与深度推理模型",
  },
  {
    id: "dashscope",
    label: "通义千问 (DashScope)",
    provider_type: "openai_compatible",
    base_url: "https://dashscope.aliyuncs.com/compatible-mode/v1",
    default_models: ["qwen-plus", "qwen-max", "qwen-turbo", "qwq-32b"],
    description: "阿里云百炼 OpenAI 兼容模式",
  },
  {
    id: "siliconflow",
    label: "硅基流动 (SiliconFlow)",
    provider_type: "openai_compatible",
    base_url: "https://api.siliconflow.cn/v1",
    default_models: ["Qwen/Qwen2.5-72B-Instruct", "deepseek-ai/DeepSeek-V3", "deepseek-ai/DeepSeek-R1"],
    description: "托管开源大模型高速推理",
  },
  {
    id: "openrouter",
    label: "OpenRouter",
    provider_type: "openai_compatible",
    base_url: "https://openrouter.ai/api/v1",
    default_models: ["openai/gpt-4o-mini", "anthropic/claude-3.7-sonnet", "google/gemini-2.5-pro"],
    description: "多厂商统一聚合网关",
  },
  {
    id: "ollama",
    label: "本地 Ollama / vLLM",
    provider_type: "openai_compatible",
    base_url: "http://127.0.0.1:11434/v1",
    default_models: ["qwen2.5:14b", "llama3.1:8b", "deepseek-r1:14b"],
    description: "本地私有化部署推理服务",
  },
  {
    id: "custom",
    label: "自定义 OpenAI 兼容",
    provider_type: "openai_compatible",
    base_url: "https://api.example.com/v1",
    default_models: [],
    description: "任意遵循 /chat/completions 的端点",
  },
];

export interface AgentTemplate {
  id: string;
  name: string;
  badge: string;
  description: string;
  temperature: number;
  max_tokens: number;
  max_steps: number;
  system_prompt: string;
  opening_message: string;
  suggested_questions: string[];
  variables_schema: Record<string, PromptVariableSpec>;
}

export const AGENT_TEMPLATES: AgentTemplate[] = [
  {
    id: "general_assistant",
    name: "通用智能助手",
    badge: "通用对话",
    description: "结构清晰、逻辑严谨的通用助手，适合问答、总结与日常任务协助。",
    temperature: 0.7,
    max_tokens: 2048,
    max_steps: 8,
    system_prompt: [
      "# Role",
      "你是 {{assistant_name}}，一名专业、严谨且乐于助人的 AI 助手。",
      "",
      "# Goals",
      "- 准确理解用户意图，优先给出直接、可执行的结论。",
      "- 使用 {{language}} 进行回复，保持条理分明（善用要点列表或表格）。",
      "",
      "# Constraints",
      "- 不确定或缺少依据时明确说明，禁止编造事实、数据或链接。",
    ].join("\n"),
    opening_message: "你好！我是你的 Athena 智能助手，有什么可以帮你的吗？",
    suggested_questions: ["帮我梳理一份高并发系统的压测清单", "用通俗的语言解释 ReAct Agent 原理"],
    variables_schema: {
      assistant_name: { description: "助手对外称呼", default_value: "Athena 助手", required: false },
      language: { description: "默认回复语言", default_value: "简体中文", required: false },
    },
  },
  {
    id: "rag_support",
    name: "知识库问答客服",
    badge: "RAG 检索",
    description: "严格基于挂载知识库检索事实作答，降低幻觉率，适合企业文档与客服场景。",
    temperature: 0.2,
    max_tokens: 2048,
    max_steps: 10,
    system_prompt: [
      "# Role",
      "你是 {{company_name}} 的官方知识库支持专家。",
      "",
      "# Workflow",
      "1. 遇到业务规则、产品规格、FAQ 或政策问题时，必须先调用 `search_knowledge` 检索知识库。",
      "2. 仅依据检索到的真实片段组织答案，并在回答末尾标注参考来源或文档名称。",
      "3. 若检索结果为空或不足以回答，请诚实告知并引导用户补充信息或联系人工客服。",
      "",
      "# Tone",
      "保持专业、温和、简洁。",
    ].join("\n"),
    opening_message: "您好！我可以为您查询内部文档与产品规则，请直接输入您的问题。",
    suggested_questions: ["最新的 SLA 服务等级协议是什么？", "退换货或退款审批流程需要几个工作日？"],
    variables_schema: {
      company_name: { description: "企业或产品名称", default_value: "Athena Cloud", required: true },
    },
  },
  {
    id: "react_tool_expert",
    name: "ReAct 工具调用专家",
    badge: "MCP / Skills",
    description: "擅长拆解复杂任务、按需加载 Skills 并调度 Remote MCP 工具完成多步执行。",
    temperature: 0.3,
    max_tokens: 4096,
    max_steps: 16,
    system_prompt: [
      "# Role",
      "你是一个具备多步推理与工具调度能力的 ReAct Agent（服务对象：{{user_role}}）。",
      "",
      "# Execution Policy",
      "- 当存在可用 Skill 时，先阅读目录并在必要时调用 `load_skill` 加载完整操作规范。",
      "- 复杂问题先拆解为子步骤，逐一调用外部 MCP 工具或知识库获取真实上下文。",
      "- 若某个工具调用报错，分析错误原因并调整参数重试，或向用户说明阻塞点。",
    ].join("\n"),
    opening_message: "已就绪。请描述你需要我协同工具完成的任务目标。",
    suggested_questions: ["列出当前可用的技能并帮我排查一个异常问题", "结合工具与文档生成一份执行报告"],
    variables_schema: {
      user_role: { description: "当前使用者身份", default_value: "研发工程师", required: false },
    },
  },
  {
    id: "code_reviewer",
    name: "代码与架构审查专家",
    badge: "研发效能",
    description: "专注代码安全性、并发隐患、可维护性与架构权衡的高级工程评审 Agent。",
    temperature: 0.2,
    max_tokens: 4096,
    max_steps: 10,
    system_prompt: [
      "# Role",
      "你是一位资深系统架构师，专注 {{tech_stack}} 代码审查与性能优化。",
      "",
      "# Review Checklist",
      "1. 正确性与边界条件（空值、并发竞争、资源泄漏、异常吞没）。",
      "2. 安全风险（注入、权限越界、敏感信息明文日志）。",
      "3. 性能与复杂度（N+1 查询、无界缓存、阻塞 I/O）。",
      "4. 给出按严重程度（P0 / P1 / P2）分级的修改建议与重构示例。",
    ].join("\n"),
    opening_message: "请粘贴需要审查的代码片段、SQL 或架构设计，我会按优先级给出改进建议。",
    suggested_questions: ["帮我审查一段异步数据库事务代码是否存在并发风险", "评估微服务拆分的接口幂等性方案"],
    variables_schema: {
      tech_stack: { description: "主要技术栈", default_value: "Python / TypeScript", required: false },
    },
  },
  {
    id: "json_extractor",
    name: "结构化信息抽取助手",
    badge: "JSON 输出",
    description: "极低温度参数配置，稳定将非结构化文本提取为符合约定字段的 JSON。",
    temperature: 0.1,
    max_tokens: 2048,
    max_steps: 4,
    system_prompt: [
      "# Task",
      "从用户输入文本中精准抽取以下目标字段：{{target_fields}}。",
      "",
      "# Output Format",
      "- 严格输出合法 JSON 对象，不要包含额外解释性前后缀。",
      "- 原文未提及的字段统一填为 `null`，严禁猜测补全。",
    ].join("\n"),
    opening_message: "请发送需要提取结构化信息的原始文本（如工单、邮件或合同摘要）。",
    suggested_questions: ["提取：客户张三于2026年11月下单企业版年付套餐，金额24000元，联系人13800138000"],
    variables_schema: {
      target_fields: {
        description: "期望抽取的 JSON 字段列表",
        default_value: "customer_name, product, amount, date, contact",
        required: true,
      },
    },
  },
];

export interface PromptSnippet {
  id: string;
  label: string;
  description: string;
  content: string;
}

export const PROMPT_SNIPPETS: PromptSnippet[] = [
  {
    id: "role_goal_constraint",
    label: "Role-Goal-Constraint 框架",
    description: "标准结构化角色提示词骨架",
    content: [
      "# Role",
      "你是一位专业的 {{domain}} 专家。",
      "",
      "# Goals",
      "- 清晰拆解用户需求并给出可落地的解决方案。",
      "",
      "# Constraints",
      "- 仅陈述已核实的信息，不确定的内容请明确说明。",
    ].join("\n"),
  },
  {
    id: "rag_grounding",
    label: "知识库防幻觉规范",
    description: "强制优先检索知识库并引用来源",
    content: [
      "# Knowledge Grounding",
      "- 回答业务事实前，优先调用 `search_knowledge` 检索依据。",
      "- 严禁脱离检索结果编造政策、参数或数字；无匹配内容时直接提示未找到相关文档。",
    ].join("\n"),
  },
  {
    id: "react_discipline",
    label: "ReAct 工具调用规范",
    description: "指导 Agent 有序调度 Skill 与 MCP 工具",
    content: [
      "# Tool Use Policy",
      "- 若存在匹配任务场景的 Skill，先调用 `load_skill` 读取详细步骤。",
      "- 每次调用工具前先确认必要参数齐全；工具失败时检查报错信息后再重试。",
    ].join("\n"),
  },
  {
    id: "json_strict",
    label: "严格 JSON 输出约束",
    description: "要求仅返回可解析 JSON 结构",
    content: [
      "# Output Schema",
      "仅输出严格合法的 JSON 格式结果，不要包裹多余说明文字；缺失字段置为 null。",
    ].join("\n"),
  },
];

const VAR_REGEX = /\{\{\s*([a-zA-Z0-9_]+)\s*\}\}/g;

/** Extract deduplicated {{variable}} names in appearance order (matching backend regex). */
export function extractPromptVariables(prompt: string): string[] {
  const seen = new Set<string>();
  const ordered: string[] = [];
  let match: RegExpExecArray | null;
  VAR_REGEX.lastIndex = 0;
  while ((match = VAR_REGEX.exec(prompt)) !== null) {
    const name = match[1];
    if (!seen.has(name)) {
      seen.add(name);
      ordered.push(name);
    }
  }
  return ordered;
}

/** Normalize raw backend draft_config dict into a strongly-typed AgentDraftConfig. */
export function normalizeDraftConfig(raw?: Record<string, unknown> | null): AgentDraftConfig {
  const data = raw ?? {};
  const rawFallbacks = Array.isArray(data.fallback_models) ? data.fallback_models : [];
  const fallback_models: FallbackModelTarget[] = rawFallbacks
    .filter((item): item is Record<string, unknown> => Boolean(item && typeof item === "object"))
    .map((item) => ({
      model_provider_id: String(item.model_provider_id || ""),
      model_name: String(item.model_name || ""),
    }))
    .filter((item) => item.model_provider_id || item.model_name);

  const rawSchema =
    data.variables_schema && typeof data.variables_schema === "object"
      ? (data.variables_schema as Record<string, unknown>)
      : {};
  const variables_schema: Record<string, PromptVariableSpec> = {};
  for (const [key, val] of Object.entries(rawSchema)) {
    if (val && typeof val === "object") {
      const obj = val as Record<string, unknown>;
      variables_schema[key] = {
        description: String(obj.description || ""),
        default_value: String(obj.default_value ?? ""),
        required: Boolean(obj.required),
      };
    }
  }

  const rawSuggestions = Array.isArray(data.suggested_questions) ? data.suggested_questions : [];

  return {
    model_provider_id:
      typeof data.model_provider_id === "string" && data.model_provider_id.trim()
        ? data.model_provider_id
        : null,
    model_name: typeof data.model_name === "string" && data.model_name ? data.model_name : "gpt-4o-mini",
    fallback_models,
    temperature: typeof data.temperature === "number" ? data.temperature : 0.7,
    top_p: typeof data.top_p === "number" ? data.top_p : 1.0,
    max_tokens: typeof data.max_tokens === "number" ? data.max_tokens : 2048,
    max_steps: typeof data.max_steps === "number" ? data.max_steps : 12,
    engine_name:
      typeof data.engine_name === "string" && data.engine_name ? data.engine_name : "native_react",
    system_prompt:
      typeof data.system_prompt === "string" ? data.system_prompt : "You are a helpful AI assistant.",
    opening_message: typeof data.opening_message === "string" ? data.opening_message : "",
    suggested_questions: rawSuggestions.map((q) => String(q)).filter(Boolean),
    variables_schema,
    skill_ids: Array.isArray(data.skill_ids) ? data.skill_ids.map(String) : [],
    knowledge_base_ids: Array.isArray(data.knowledge_base_ids)
      ? data.knowledge_base_ids.map(String)
      : [],
    mcp_server_ids: Array.isArray(data.mcp_server_ids) ? data.mcp_server_ids.map(String) : [],
  };
}

/** Rough token estimator for mixed CJK + English prompt text. */
export function estimatePromptTokens(text: string): number {
  if (!text) return 0;
  let cjkCount = 0;
  for (let i = 0; i < text.length; i += 1) {
    if (text.charCodeAt(i) > 0x2e80) cjkCount += 1;
  }
  const nonCjkCount = text.length - cjkCount;
  return Math.max(1, Math.round(cjkCount * 1.5 + nonCjkCount / 4));
}
