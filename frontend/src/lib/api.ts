/** Typed REST and SSE streaming client for Athena Backend API. */

import { demoSandbox, LOCAL_DEMO_TOKEN } from "@/lib/demo-sandbox";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "/api/v1";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export interface UserProfile {
  id: string;
  tenant_id: string;
  email: string;
  display_name: string;
  is_active?: boolean;
  created_at?: string;
}

export interface ApiKeyItem {
  id: string;
  name: string;
  key_prefix: string;
  scopes: string[];
  is_active: boolean;
  last_used_at: string | null;
  created_at: string;
}

export interface ApiKeyCreateResponse extends ApiKeyItem {
  plaintext_key: string;
}

export interface ModelProviderItem {
  id: string;
  name: string;
  provider_type: string;
  base_url: string;
  masked_api_key: string;
  default_models: string[];
  rate_limit_rpm: number;
  rate_limit_tpm: number;
  is_active: boolean;
  created_at: string;
}

export interface ModelProviderCreatePayload {
  name: string;
  provider_type?: string;
  base_url: string;
  api_key: string;
  default_models: string[];
  rate_limit_rpm?: number;
  rate_limit_tpm?: number;
}

export interface ModelProviderUpdatePayload {
  name?: string;
  provider_type?: string;
  base_url?: string;
  api_key?: string;
  default_models?: string[];
  rate_limit_rpm?: number;
  rate_limit_tpm?: number;
}

export interface FallbackModelTarget {
  model_provider_id: string;
  model_name: string;
}

export interface PromptVariableSpec {
  description: string;
  default_value: string;
  required: boolean;
}

export interface AgentDraftConfig {
  model_provider_id: string | null;
  model_name: string;
  fallback_models: FallbackModelTarget[];
  temperature: number;
  top_p: number;
  max_tokens: number;
  max_steps: number;
  engine_name: string;
  system_prompt: string;
  opening_message: string;
  suggested_questions: string[];
  variables_schema: Record<string, PromptVariableSpec>;
  skill_ids: string[];
  knowledge_base_ids: string[];
  mcp_server_ids: string[];
}

export interface AgentItem {
  id: string;
  name: string;
  description: string;
  draft_config: Record<string, unknown>;
  active_release_id: string | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface AgentCreatePayload {
  name: string;
  description?: string;
  draft_config: Partial<AgentDraftConfig>;
}

export interface AgentUpdatePayload {
  name?: string;
  description?: string;
  draft_config?: AgentDraftConfig;
}

export interface PromptVersionItem {
  id: string;
  agent_id: string;
  version_num: number;
  system_prompt: string;
  variables_schema: Record<string, PromptVariableSpec>;
  commit_message: string;
  created_by: string;
  created_at: string;
}

export interface ReleaseItem {
  id: string;
  agent_id: string;
  release_version: string;
  snapshot: Record<string, unknown>;
  is_active: boolean;
  published_by: string;
  published_at: string;
}

export interface SessionMessageItem {
  id: string;
  session_id: string;
  trace_id: string | null;
  role: string;
  content: string;
  tool_calls: Array<Record<string, unknown>> | null;
  tool_call_id: string | null;
  created_at: string;
}

export interface SkillItem {
  id: string;
  name: string;
  slug: string;
  description: string;
  instructions_md: string;
  resources: Record<string, unknown>;
  version: number;
  is_enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface SkillCreatePayload {
  name: string;
  slug: string;
  description: string;
  instructions_md: string;
}

export interface KnowledgeBaseItem {
  id: string;
  name: string;
  description: string;
  embedding_model: string;
  chunk_size: number;
  chunk_overlap: number;
  created_at: string;
}

export interface KnowledgeBaseCreatePayload {
  name: string;
  description?: string;
  chunk_size?: number;
  chunk_overlap?: number;
}

export interface DocumentItem {
  id: string;
  kb_id: string;
  filename: string;
  content_hash: string;
  status: string;
  error_message: string | null;
  chunk_count: number;
  created_at: string;
}

export interface MCPServerItem {
  id: string;
  name: string;
  transport: string;
  endpoint_url: string;
  cached_tools: Array<{
    name: string;
    description?: string;
    inputSchema?: Record<string, unknown>;
  }>;
  timeout_ms: number;
  is_enabled: boolean;
  last_synced_at: string | null;
  created_at: string;
}

export interface MCPServerCreatePayload {
  name: string;
  transport?: "streamable_http" | "sse";
  endpoint_url: string;
  auth_headers?: Record<string, string>;
  timeout_ms?: number;
}

export interface TraceSummary {
  id: string;
  agent_id: string;
  source: string;
  status: string;
  ttft_ms: number | null;
  total_latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  estimated_cost_usd?: number;
  input_preview: string;
  output_preview: string;
  error_message?: string | null;
  created_at: string;
}

export interface MetricsOverview {
  total_traces: number;
  error_count: number;
  error_rate: number;
  avg_ttft_ms: number | null;
  p50_latency_ms: number;
  p95_latency_ms: number;
  p99_latency_ms: number;
  total_tokens: number;
  estimated_cost_usd: number;
}

export interface SSEEvent {
  event: string;
  data: Record<string, unknown>;
}

function parseErrorMessage(rawText: string, status: number): string {
  if (!rawText) return `HTTP ${status}`;
  try {
    const parsed = JSON.parse(rawText) as {
      detail?: string | Array<{ loc?: unknown[]; msg?: string }>;
      message?: string;
    };
    if (typeof parsed.detail === "string") {
      return parsed.detail;
    }
    if (Array.isArray(parsed.detail) && parsed.detail.length > 0) {
      return parsed.detail
        .map((item) => {
          const path = Array.isArray(item.loc) ? item.loc.slice(1).join(".") : "";
          return path ? `${path}: ${item.msg || "invalid"}` : String(item.msg || "invalid");
        })
        .join("; ");
    }
    if (typeof parsed.message === "string") {
      return parsed.message;
    }
  } catch {
    // raw text fallback
  }
  return rawText;
}

async function request<T>(path: string, token: string | null, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
  const resp = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!resp.ok) {
    const text = await resp.text();
    throw new ApiError(parseErrorMessage(text, resp.status), resp.status);
  }
  if (resp.status === 204) {
    return undefined as T;
  }
  const text = await resp.text();
  if (!text) {
    return undefined as T;
  }
  return JSON.parse(text) as T;
}

export const athenaApi = {
  register: (email: string, password: string, display_name: string) =>
    request<{ access_token: string; user: UserProfile }>("/auth/register", null, {
      method: "POST",
      body: JSON.stringify({ email, password, display_name }),
    }),

  login: (email: string, password: string) =>
    request<{ access_token: string; user: UserProfile }>("/auth/login", null, {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),

  createDemoSession: (clientId: string) =>
    request<{ access_token: string; user: UserProfile }>("/auth/demo-session", null, {
      method: "POST",
      body: JSON.stringify({ client_id: clientId }),
    }),

  me: (token: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.me())
      : request<UserProfile>("/auth/me", token),

  listApiKeys: (token: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.listApiKeys())
      : request<ApiKeyItem[]>("/auth/api-keys", token),
  createApiKey: (token: string, name: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.createApiKey(name))
      : request<ApiKeyCreateResponse>("/auth/api-keys", token, {
          method: "POST",
          body: JSON.stringify({ name, scopes: ["*"] }),
        }),
  revokeApiKey: (token: string, keyId: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.revokeApiKey(keyId))
      : request<void>(`/auth/api-keys/${keyId}`, token, { method: "DELETE" }),

  // Model Providers
  listModelProviders: (token: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.listModelProviders())
      : request<ModelProviderItem[]>("/model-providers", token),
  createModelProvider: (token: string, payload: ModelProviderCreatePayload) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.createModelProvider(payload))
      : request<ModelProviderItem>("/model-providers", token, {
          method: "POST",
          body: JSON.stringify(payload),
        }),
  updateModelProvider: (token: string, providerId: string, payload: ModelProviderUpdatePayload) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.updateModelProvider(providerId, payload))
      : request<ModelProviderItem>(`/model-providers/${providerId}`, token, {
          method: "PATCH",
          body: JSON.stringify(payload),
        }),
  deleteModelProvider: (token: string, providerId: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.deleteModelProvider(providerId))
      : request<void>(`/model-providers/${providerId}`, token, { method: "DELETE" }),

  // Agents
  listAgents: (token: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.listAgents())
      : request<AgentItem[]>("/agents", token),
  getAgent: (token: string, agentId: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.getAgent(agentId))
      : request<AgentItem>(`/agents/${agentId}`, token),
  createAgent: (token: string, payload: AgentCreatePayload) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.createAgent(payload))
      : request<AgentItem>("/agents", token, {
          method: "POST",
          body: JSON.stringify(payload),
        }),
  updateAgent: (token: string, agentId: string, payload: AgentUpdatePayload) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.updateAgent(agentId, payload))
      : request<AgentItem>(`/agents/${agentId}`, token, {
          method: "PATCH",
          body: JSON.stringify(payload),
        }),
  deleteAgent: (token: string, agentId: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.deleteAgent(agentId))
      : request<void>(`/agents/${agentId}`, token, { method: "DELETE" }),

  // Prompt Versions & Releases
  listPromptVersions: (token: string, agentId: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.listPromptVersions(agentId))
      : request<PromptVersionItem[]>(`/agents/${agentId}/prompts`, token),
  createPromptVersion: (
    token: string,
    agentId: string,
    payload: {
      system_prompt: string;
      variables_schema?: Record<string, PromptVariableSpec>;
      commit_message?: string;
    },
  ) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.createPromptVersion(agentId, payload))
      : request<PromptVersionItem>(`/agents/${agentId}/prompts`, token, {
          method: "POST",
          body: JSON.stringify(payload),
        }),

  listReleases: (token: string, agentId: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.listReleases(agentId))
      : request<ReleaseItem[]>(`/agents/${agentId}/releases`, token),
  publishRelease: (
    token: string,
    agentId: string,
    payload: { release_version: string; prompt_version_id?: string | null },
  ) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.publishRelease(agentId, payload))
      : request<ReleaseItem>(`/agents/${agentId}/releases`, token, {
          method: "POST",
          body: JSON.stringify(payload),
        }),

  // Assets: Skills, Knowledge Bases, MCP Servers
  listSkills: (token: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.listSkills())
      : request<SkillItem[]>("/assets/skills", token),
  createSkill: (token: string, payload: SkillCreatePayload) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.createSkill(payload))
      : request<SkillItem>("/assets/skills", token, {
          method: "POST",
          body: JSON.stringify(payload),
        }),
  deleteSkill: (token: string, skillId: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.deleteSkill(skillId))
      : request<void>(`/assets/skills/${skillId}`, token, { method: "DELETE" }),

  listKnowledgeBases: (token: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.listKnowledgeBases())
      : request<KnowledgeBaseItem[]>("/assets/knowledge-bases", token),
  createKnowledgeBase: (token: string, payload: KnowledgeBaseCreatePayload) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.createKnowledgeBase(payload))
      : request<KnowledgeBaseItem>("/assets/knowledge-bases", token, {
          method: "POST",
          body: JSON.stringify(payload),
        }),
  listDocuments: (token: string, kbId: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.listDocuments(kbId))
      : request<DocumentItem[]>(`/assets/knowledge-bases/${kbId}/documents`, token),
  ingestDocument: (
    token: string,
    kbId: string,
    payload: { filename: string; content: string; metadata?: Record<string, unknown> },
  ) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.ingestDocument(kbId, payload))
      : request<DocumentItem>(`/assets/knowledge-bases/${kbId}/documents`, token, {
          method: "POST",
          body: JSON.stringify(payload),
        }),

  listMCPServers: (token: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.listMCPServers())
      : request<MCPServerItem[]>("/assets/mcp-servers", token),
  createMCPServer: (token: string, payload: MCPServerCreatePayload) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.createMCPServer(payload))
      : request<MCPServerItem>("/assets/mcp-servers", token, {
          method: "POST",
          body: JSON.stringify(payload),
        }),
  syncMCPServer: (token: string, serverId: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.syncMCPServer(serverId))
      : request<MCPServerItem>(`/assets/mcp-servers/${serverId}/sync`, token, {
          method: "POST",
        }),
  deleteMCPServer: (token: string, serverId: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.deleteMCPServer(serverId))
      : request<void>(`/assets/mcp-servers/${serverId}`, token, { method: "DELETE" }),

  // Observability
  listTraces: (token: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.listTraces())
      : request<TraceSummary[]>("/observability/traces", token),
  metricsOverview: (token: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.metricsOverview())
      : request<MetricsOverview>("/observability/metrics/overview", token),

  // Runtime & Sessions
  getSessionMessages: (token: string, sessionId: string) =>
    token === LOCAL_DEMO_TOKEN
      ? Promise.resolve(demoSandbox.getSessionMessages(sessionId))
      : request<SessionMessageItem[]>(`/runtime/sessions/${sessionId}/messages`, token),

  async streamPlaygroundChat(
    token: string,
    agentId: string,
    payload: {
      message: string;
      session_id?: string | null;
      variables?: Record<string, string>;
    },
    onEvent: (ev: SSEEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    if (token === LOCAL_DEMO_TOKEN) {
      await demoSandbox.streamPlaygroundChat(agentId, payload, onEvent, signal);
      return;
    }
    const resp = await fetch(`${API_BASE}/runtime/agents/${agentId}/playground`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({
        message: payload.message,
        session_id: payload.session_id || undefined,
        variables: payload.variables || {},
        stream: true,
      }),
      signal,
    });
    if (!resp.ok || !resp.body) {
      const text = await resp.text();
      throw new Error(parseErrorMessage(text, resp.status));
    }

    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() || "";

      for (const block of blocks) {
        const lines = block.split("\n");
        let eventName = "message";
        let dataStr = "";
        for (const line of lines) {
          if (line.startsWith("event:")) eventName = line.slice(6).trim();
          if (line.startsWith("data:")) dataStr += line.slice(5).trim();
        }
        if (dataStr) {
          try {
            onEvent({ event: eventName, data: JSON.parse(dataStr) as Record<string, unknown> });
          } catch {
            // ignore malformed heartbeat frames
          }
        }
      }
    }
  },
};
