/** Browser-local offline demo sandbox used when ?demo=1 is active without a live backend. */

import type {
  AgentCreatePayload,
  AgentItem,
  AgentUpdatePayload,
  ApiKeyCreateResponse,
  ApiKeyItem,
  DocumentItem,
  KnowledgeBaseCreatePayload,
  KnowledgeBaseItem,
  MCPServerCreatePayload,
  MCPServerItem,
  MetricsOverview,
  ModelProviderCreatePayload,
  ModelProviderItem,
  ModelProviderUpdatePayload,
  PromptVariableSpec,
  PromptVersionItem,
  ReleaseItem,
  SessionMessageItem,
  SkillCreatePayload,
  SkillItem,
  SSEEvent,
  TraceSummary,
  UserProfile,
} from "@/lib/api";

export const LOCAL_DEMO_TOKEN = "ath_local_demo_sandbox";
const SANDBOX_STORAGE_KEY = "athena_demo_sandbox_state";

interface SandboxState {
  user: UserProfile;
  providers: ModelProviderItem[];
  agents: AgentItem[];
  promptVersions: Record<string, PromptVersionItem[]>;
  releases: Record<string, ReleaseItem[]>;
  skills: SkillItem[];
  knowledgeBases: KnowledgeBaseItem[];
  documents: Record<string, DocumentItem[]>;
  mcpServers: MCPServerItem[];
  apiKeys: ApiKeyItem[];
  traces: TraceSummary[];
  sessions: Record<string, SessionMessageItem[]>;
}

function makeUuid(seed: string): string {
  const hex = Array.from(seed)
    .map((ch) => ch.charCodeAt(0).toString(16).padStart(2, "0"))
    .join("")
    .padEnd(32, "0")
    .slice(0, 32);
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-4${hex.slice(13, 16)}-a${hex.slice(17, 20)}-${hex.slice(20, 32)}`;
}

function randomId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return makeUuid(`${Date.now()}${Math.random()}`);
}

function createInitialSandboxState(): SandboxState {
  const now = new Date().toISOString();
  const tenantId = makeUuid("demo-tenant-local");
  const userId = makeUuid("demo-user-local");
  const providerId = makeUuid("demo-provider-local");
  const skillId = makeUuid("demo-skill-triage");
  const kbId = makeUuid("demo-kb-arch");
  const agentId = makeUuid("demo-agent-arch");
  const promptVerId = makeUuid("demo-prompt-v1");

  return {
    user: {
      id: userId,
      tenant_id: tenantId,
      email: "guest@demo.athena.local",
      display_name: "本地沙箱访客",
      is_active: true,
      created_at: now,
    },
    providers: [
      {
        id: providerId,
        name: "Athena 本地体验网关 (Sandbox)",
        provider_type: "demo_mock",
        base_url: "https://sandbox.athena.local/v1",
        masked_api_key: "sk-d...mock",
        default_models: ["athena-demo-react-v1", "athena-demo-fast"],
        rate_limit_rpm: 600,
        rate_limit_tpm: 200000,
        is_active: true,
        created_at: now,
      },
    ],
    skills: [
      {
        id: skillId,
        name: "故障排查标准作业程序",
        slug: "incident-triage",
        description: "定位线上延迟、5xx 异常或容灾链路失效时按需加载的操作规范。",
        instructions_md:
          "# 故障排查 SOP\n1. 查看 Trace P95 与 TTFT 延迟。\n2. 验证 ModelProvider 容灾链配置。\n3. 检索架构知识库输出恢复方案。",
        resources: {},
        version: 1,
        is_enabled: true,
        created_at: now,
        updated_at: now,
      },
    ],
    knowledgeBases: [
      {
        id: kbId,
        name: "Athena 平台架构手册",
        description: "内置体验知识库：包含多租户隔离、ReAct 引擎与 OpenAI 兼容协议说明。",
        embedding_model: "local-hash-128",
        chunk_size: 512,
        chunk_overlap: 64,
        created_at: now,
      },
    ],
    documents: {
      [kbId]: [
        {
          id: makeUuid("demo-doc-1"),
          kb_id: kbId,
          filename: "athena-architecture-faq.md",
          content_hash: "demo-hash-001",
          status: "indexed",
          error_message: null,
          chunk_count: 3,
          created_at: now,
        },
      ],
    },
    mcpServers: [
      {
        id: makeUuid("demo-mcp-ops"),
        name: "Observability Ops MCP (示例)",
        transport: "streamable_http",
        endpoint_url: "https://mcp-demo.athena.local/mcp",
        cached_tools: [
          { name: "query_service_health", description: "查询核心微服务健康状态" },
          { name: "inspect_error_budget", description: "检查当前 SLO 错误预算" },
        ],
        timeout_ms: 15000,
        is_enabled: true,
        last_synced_at: now,
        created_at: now,
      },
    ],
    agents: [
      {
        id: agentId,
        name: "Athena 架构与排障专家 (离线沙箱)",
        description: "预置知识库检索与 Skill 的体验版 ReAct Agent，可免密直接对话测试。",
        draft_config: {
          model_provider_id: providerId,
          model_name: "athena-demo-react-v1",
          fallback_models: [],
          temperature: 0.4,
          top_p: 0.95,
          max_tokens: 2048,
          max_steps: 10,
          engine_name: "native_react",
          system_prompt:
            "# Role\n你是运行在 {{env_name}} 环境的 Athena 架构与排障专家。\n\n# Workflow\n1. 遇到平台架构或故障排查问题时，优先调用 `search_knowledge` 检索文档，必要时加载 `incident-triage` 技能。\n2. 结合检索结果给出结构化、可落地的建议。",
          opening_message:
            "欢迎进入 Athena 免登录体验版（当前运行在本地离线沙箱）！你可以自由编排 Prompt、调整参数并在右侧发起模拟流式对话。",
          suggested_questions: [
            "Athena 的多租户隔离和 ReAct 工具调用是如何设计的？",
            "如何接入自己的 OpenAI / DeepSeek 模型供应商？",
          ],
          variables_schema: {
            env_name: {
              description: "当前演示环境标识",
              default_value: "sandbox",
              required: false,
            },
          },
          skill_ids: [skillId],
          knowledge_base_ids: [kbId],
          mcp_server_ids: [],
        },
        active_release_id: null,
        status: "active",
        created_at: now,
        updated_at: now,
      },
    ],
    promptVersions: {
      [agentId]: [
        {
          id: promptVerId,
          agent_id: agentId,
          version_num: 1,
          system_prompt:
            "# Role\n你是运行在 {{env_name}} 环境的 Athena 架构与排障专家。\n\n# Workflow\n1. 遇到平台架构或故障排查问题时，优先调用 `search_knowledge` 检索文档，必要时加载 `incident-triage` 技能。\n2. 结合检索结果给出结构化、可落地的建议。",
          variables_schema: {
            env_name: {
              description: "当前演示环境标识",
              default_value: "sandbox",
              required: false,
            },
          },
          commit_message: "Initial demo prompt version",
          created_by: userId,
          created_at: now,
        },
      ],
    },
    releases: {},
    apiKeys: [],
    traces: [],
    sessions: {},
  };
}

let memoryState: SandboxState | null = null;

function readState(): SandboxState {
  if (memoryState) return memoryState;
  if (typeof window !== "undefined") {
    const raw = window.localStorage.getItem(SANDBOX_STORAGE_KEY);
    if (raw) {
      try {
        memoryState = JSON.parse(raw) as SandboxState;
        return memoryState;
      } catch {
        // reset corrupted state
      }
    }
  }
  memoryState = createInitialSandboxState();
  writeState(memoryState);
  return memoryState;
}

function writeState(next: SandboxState): void {
  memoryState = next;
  if (typeof window !== "undefined") {
    window.localStorage.setItem(SANDBOX_STORAGE_KEY, JSON.stringify(next));
  }
}

export function resetLocalDemoSandbox(): void {
  memoryState = createInitialSandboxState();
  writeState(memoryState);
}

function maskKey(key: string): string {
  const clean = key.trim();
  if (clean.length <= 8) return "****";
  return `${clean.slice(0, 4)}...${clean.slice(-4)}`;
}

export const demoSandbox = {
  me(): UserProfile {
    return readState().user;
  },

  listApiKeys(): ApiKeyItem[] {
    return readState().apiKeys;
  },

  createApiKey(name: string): ApiKeyCreateResponse {
    const state = readState();
    const id = randomId();
    const plaintext = `ath_demo_${id.replace(/-/g, "").slice(0, 24)}`;
    const item: ApiKeyItem = {
      id,
      name,
      key_prefix: plaintext.slice(0, 12),
      scopes: ["*"],
      is_active: true,
      last_used_at: null,
      created_at: new Date().toISOString(),
    };
    state.apiKeys = [item, ...state.apiKeys];
    writeState(state);
    return { ...item, plaintext_key: plaintext };
  },

  revokeApiKey(keyId: string): void {
    const state = readState();
    state.apiKeys = state.apiKeys.filter((k) => k.id !== keyId);
    writeState(state);
  },

  listModelProviders(): ModelProviderItem[] {
    return readState().providers;
  },

  createModelProvider(payload: ModelProviderCreatePayload): ModelProviderItem {
    const state = readState();
    const item: ModelProviderItem = {
      id: randomId(),
      name: payload.name,
      provider_type: payload.provider_type || "openai_compatible",
      base_url: payload.base_url,
      masked_api_key: maskKey(payload.api_key),
      default_models: payload.default_models,
      rate_limit_rpm: payload.rate_limit_rpm ?? 600,
      rate_limit_tpm: payload.rate_limit_tpm ?? 200000,
      is_active: true,
      created_at: new Date().toISOString(),
    };
    state.providers = [item, ...state.providers];
    writeState(state);
    return item;
  },

  updateModelProvider(providerId: string, payload: ModelProviderUpdatePayload): ModelProviderItem {
    const state = readState();
    const idx = state.providers.findIndex((p) => p.id === providerId);
    if (idx === -1) throw new Error("Model provider not found.");
    const current = state.providers[idx];
    const updated: ModelProviderItem = {
      ...current,
      ...(payload.name !== undefined ? { name: payload.name } : {}),
      ...(payload.base_url !== undefined ? { base_url: payload.base_url } : {}),
      ...(payload.api_key && payload.api_key.trim()
        ? { masked_api_key: maskKey(payload.api_key) }
        : {}),
      ...(payload.default_models !== undefined ? { default_models: payload.default_models } : {}),
      ...(payload.rate_limit_rpm !== undefined ? { rate_limit_rpm: payload.rate_limit_rpm } : {}),
      ...(payload.rate_limit_tpm !== undefined ? { rate_limit_tpm: payload.rate_limit_tpm } : {}),
    };
    state.providers[idx] = updated;
    writeState(state);
    return updated;
  },

  deleteModelProvider(providerId: string): void {
    const state = readState();
    state.providers = state.providers.filter((p) => p.id !== providerId);
    writeState(state);
  },

  listAgents(): AgentItem[] {
    return readState().agents;
  },

  getAgent(agentId: string): AgentItem {
    const found = readState().agents.find((a) => a.id === agentId);
    if (!found) throw new Error("Agent not found.");
    return found;
  },

  createAgent(payload: AgentCreatePayload): AgentItem {
    const state = readState();
    const now = new Date().toISOString();
    const id = randomId();
    const agent: AgentItem = {
      id,
      name: payload.name,
      description: payload.description || "",
      draft_config: { ...payload.draft_config },
      active_release_id: null,
      status: "active",
      created_at: now,
      updated_at: now,
    };
    state.agents = [agent, ...state.agents];
    state.promptVersions[id] = [
      {
        id: randomId(),
        agent_id: id,
        version_num: 1,
        system_prompt: String(payload.draft_config.system_prompt || "You are a helpful AI assistant."),
        variables_schema:
          (payload.draft_config.variables_schema as Record<string, PromptVariableSpec>) || {},
        commit_message: "Initial prompt version",
        created_by: state.user.id,
        created_at: now,
      },
    ];
    writeState(state);
    return agent;
  },

  updateAgent(agentId: string, payload: AgentUpdatePayload): AgentItem {
    const state = readState();
    const idx = state.agents.findIndex((a) => a.id === agentId);
    if (idx === -1) throw new Error("Agent not found.");
    const current = state.agents[idx];
    const updated: AgentItem = {
      ...current,
      ...(payload.name !== undefined ? { name: payload.name } : {}),
      ...(payload.description !== undefined ? { description: payload.description } : {}),
      ...(payload.draft_config !== undefined
        ? { draft_config: { ...payload.draft_config } }
        : {}),
      updated_at: new Date().toISOString(),
    };
    state.agents[idx] = updated;
    writeState(state);
    return updated;
  },

  deleteAgent(agentId: string): void {
    const state = readState();
    state.agents = state.agents.filter((a) => a.id !== agentId);
    writeState(state);
  },

  listPromptVersions(agentId: string): PromptVersionItem[] {
    return readState().promptVersions[agentId] || [];
  },

  createPromptVersion(
    agentId: string,
    payload: {
      system_prompt: string;
      variables_schema?: Record<string, PromptVariableSpec>;
      commit_message?: string;
    },
  ): PromptVersionItem {
    const state = readState();
    const list = state.promptVersions[agentId] || [];
    const nextNum = list.length > 0 ? Math.max(...list.map((v) => v.version_num)) + 1 : 1;
    const item: PromptVersionItem = {
      id: randomId(),
      agent_id: agentId,
      version_num: nextNum,
      system_prompt: payload.system_prompt,
      variables_schema: payload.variables_schema || {},
      commit_message: payload.commit_message || "",
      created_by: state.user.id,
      created_at: new Date().toISOString(),
    };
    state.promptVersions[agentId] = [item, ...list];
    const agent = state.agents.find((a) => a.id === agentId);
    if (agent) {
      agent.draft_config = { ...agent.draft_config, system_prompt: payload.system_prompt };
    }
    writeState(state);
    return item;
  },

  listReleases(agentId: string): ReleaseItem[] {
    return readState().releases[agentId] || [];
  },

  publishRelease(
    agentId: string,
    payload: { release_version: string; prompt_version_id?: string | null },
  ): ReleaseItem {
    const state = readState();
    const agent = state.agents.find((a) => a.id === agentId);
    if (!agent) throw new Error("Agent not found.");
    const list = (state.releases[agentId] || []).map((r) => ({ ...r, is_active: false }));
    const rel: ReleaseItem = {
      id: randomId(),
      agent_id: agentId,
      release_version: payload.release_version,
      snapshot: { ...agent.draft_config, release_version: payload.release_version },
      is_active: true,
      published_by: state.user.id,
      published_at: new Date().toISOString(),
    };
    state.releases[agentId] = [rel, ...list];
    agent.active_release_id = rel.id;
    writeState(state);
    return rel;
  },

  listSkills(): SkillItem[] {
    return readState().skills;
  },

  createSkill(payload: SkillCreatePayload): SkillItem {
    const state = readState();
    const now = new Date().toISOString();
    const item: SkillItem = {
      id: randomId(),
      name: payload.name,
      slug: payload.slug,
      description: payload.description,
      instructions_md: payload.instructions_md,
      resources: {},
      version: 1,
      is_enabled: true,
      created_at: now,
      updated_at: now,
    };
    state.skills = [item, ...state.skills];
    writeState(state);
    return item;
  },

  deleteSkill(skillId: string): void {
    const state = readState();
    state.skills = state.skills.filter((s) => s.id !== skillId);
    writeState(state);
  },

  listKnowledgeBases(): KnowledgeBaseItem[] {
    return readState().knowledgeBases;
  },

  createKnowledgeBase(payload: KnowledgeBaseCreatePayload): KnowledgeBaseItem {
    const state = readState();
    const item: KnowledgeBaseItem = {
      id: randomId(),
      name: payload.name,
      description: payload.description || "",
      embedding_model: "local-hash-128",
      chunk_size: payload.chunk_size ?? 512,
      chunk_overlap: payload.chunk_overlap ?? 64,
      created_at: new Date().toISOString(),
    };
    state.knowledgeBases = [item, ...state.knowledgeBases];
    writeState(state);
    return item;
  },

  listDocuments(kbId: string): DocumentItem[] {
    return readState().documents[kbId] || [];
  },

  ingestDocument(kbId: string, payload: { filename: string; content: string }): DocumentItem {
    const state = readState();
    const doc: DocumentItem = {
      id: randomId(),
      kb_id: kbId,
      filename: payload.filename,
      content_hash: `local-${Date.now()}`,
      status: "indexed",
      error_message: null,
      chunk_count: Math.max(1, Math.ceil(payload.content.length / 400)),
      created_at: new Date().toISOString(),
    };
    state.documents[kbId] = [doc, ...(state.documents[kbId] || [])];
    writeState(state);
    return doc;
  },

  listMCPServers(): MCPServerItem[] {
    return readState().mcpServers;
  },

  createMCPServer(payload: MCPServerCreatePayload): MCPServerItem {
    const state = readState();
    const item: MCPServerItem = {
      id: randomId(),
      name: payload.name,
      transport: payload.transport || "streamable_http",
      endpoint_url: payload.endpoint_url,
      cached_tools: [],
      timeout_ms: payload.timeout_ms ?? 15000,
      is_enabled: true,
      last_synced_at: null,
      created_at: new Date().toISOString(),
    };
    state.mcpServers = [item, ...state.mcpServers];
    writeState(state);
    return item;
  },

  syncMCPServer(serverId: string): MCPServerItem {
    const state = readState();
    const found = state.mcpServers.find((m) => m.id === serverId);
    if (!found) throw new Error("MCP server not found.");
    if (found.cached_tools.length === 0) {
      found.cached_tools = [{ name: "sandbox_ping", description: "模拟 MCP 工具探测" }];
    }
    found.last_synced_at = new Date().toISOString();
    writeState(state);
    return found;
  },

  deleteMCPServer(serverId: string): void {
    const state = readState();
    state.mcpServers = state.mcpServers.filter((m) => m.id !== serverId);
    writeState(state);
  },

  listTraces(): TraceSummary[] {
    return readState().traces;
  },

  metricsOverview(): MetricsOverview {
    const traces = readState().traces;
    const total = traces.length;
    const errors = traces.filter((t) => t.status !== "ok").length;
    const latencies = traces.map((t) => t.total_latency_ms).sort((a, b) => a - b);
    const totalTokens = traces.reduce(
      (sum, t) => sum + t.prompt_tokens + t.completion_tokens,
      0,
    );
    const p = (ratio: number) =>
      latencies.length === 0 ? 0 : latencies[Math.min(latencies.length - 1, Math.floor(latencies.length * ratio))];
    return {
      total_traces: total,
      error_count: errors,
      error_rate: total === 0 ? 0 : errors / total,
      avg_ttft_ms: total === 0 ? null : 120,
      p50_latency_ms: p(0.5),
      p95_latency_ms: p(0.95),
      p99_latency_ms: p(0.99),
      total_tokens: totalTokens,
      estimated_cost_usd: 0,
    };
  },

  getSessionMessages(sessionId: string): SessionMessageItem[] {
    return readState().sessions[sessionId] || [];
  },

  async streamPlaygroundChat(
    agentId: string,
    payload: {
      message: string;
      session_id?: string | null;
      variables?: Record<string, string>;
    },
    onEvent: (ev: SSEEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    const state = readState();
    const agent = state.agents.find((a) => a.id === agentId);
    if (!agent) throw new Error("Agent not found.");
    const traceId = randomId();
    const sessionId = payload.session_id || randomId();

    const sleep = (ms: number) =>
      new Promise<void>((resolve, reject) => {
        if (signal?.aborted) {
          reject(new DOMException("Aborted", "AbortError"));
          return;
        }
        const timer = setTimeout(resolve, ms);
        signal?.addEventListener(
          "abort",
          () => {
            clearTimeout(timer);
            reject(new DOMException("Aborted", "AbortError"));
          },
          { once: true },
        );
      });

    onEvent({
      event: "meta",
      data: { trace_id: traceId, session_id: sessionId, release_version: "draft" },
    });
    await sleep(60);
    onEvent({ event: "step_start", data: { step: 1 } });

    const kbIds = Array.isArray(agent.draft_config.knowledge_base_ids)
      ? agent.draft_config.knowledge_base_ids
      : [];
    if (kbIds.length > 0) {
      const callId = `call_sandbox_${Date.now()}`;
      onEvent({
        event: "tool_call_start",
        data: {
          call_id: callId,
          source: "rag",
          tool_name: "search_knowledge",
          arguments: { query: payload.message, top_k: 3 },
        },
      });
      await sleep(160);
      onEvent({
        event: "tool_call_result",
        data: {
          call_id: callId,
          source: "rag",
          tool_name: "search_knowledge",
          status: "ok",
          latency_ms: 42,
          result_preview:
            '{"results":[{"content":"Athena 采用多租户强隔离设计，支持 NativeReActEngine、Skills 渐进式披露与混合 RAG 检索。","score":0.92}]}',
        },
      });
      await sleep(60);
      onEvent({ event: "step_start", data: { step: 2 } });
    }

    const varNote =
      payload.variables && Object.keys(payload.variables).length > 0
        ? `\n- 已注入 Prompt 变量：\`${JSON.stringify(payload.variables)}\``
        : "";
    const modelName = String(agent.draft_config.model_name || "athena-demo-react-v1");
    const reply =
      `已收到你的体验测试：**${payload.message}**\n\n` +
      `当前正运行在 **离线本地沙箱模式**（模型 \`${modelName}\`）：` +
      `${varNote}\n- 若启动本地 FastAPI 后端，\`?demo=1\` 将自动切换为真实的后端多租户体验工作空间。`;

    for (let i = 0; i < reply.length; i += 14) {
      await sleep(24);
      onEvent({ event: "token", data: { delta: reply.slice(i, i + 14) } });
    }

    const promptTokens = Math.max(28, payload.message.length * 2);
    const completionTokens = Math.max(24, Math.round(reply.length / 2));
    onEvent({
      event: "done",
      data: {
        trace_id: traceId,
        session_id: sessionId,
        ttft_ms: 140,
        total_latency_ms: 420,
        usage: {
          prompt_tokens: promptTokens,
          completion_tokens: completionTokens,
          total_tokens: promptTokens + completionTokens,
        },
      },
    });

    state.traces = [
      {
        id: traceId,
        agent_id: agentId,
        source: "playground",
        status: "ok",
        ttft_ms: 140,
        total_latency_ms: 420,
        prompt_tokens: promptTokens,
        completion_tokens: completionTokens,
        input_preview: payload.message.slice(0, 120),
        output_preview: reply.slice(0, 120),
        created_at: new Date().toISOString(),
      },
      ...state.traces,
    ];
    writeState(state);
  },
};
