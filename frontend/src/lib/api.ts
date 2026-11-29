/** Typed REST and SSE streaming client for Athena Backend API. */

const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "/api/v1";

export interface UserProfile {
  id: string;
  tenant_id: string;
  email: string;
  display_name: string;
}

export interface AgentItem {
  id: string;
  name: string;
  description: string;
  draft_config: Record<string, unknown>;
  active_release_id: string | null;
  status: string;
}

export interface SkillItem {
  id: string;
  name: string;
  slug: string;
  description: string;
  version: number;
  is_enabled: boolean;
}

export interface KnowledgeBaseItem {
  id: string;
  name: string;
  description: string;
  chunk_size: number;
}

export interface MCPServerItem {
  id: string;
  name: string;
  endpoint_url: string;
  cached_tools: Array<{ name: string; description?: string }>;
  is_enabled: boolean;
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
  input_preview: string;
  output_preview: string;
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

async function request<T>(path: string, token: string | null, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  };
  const resp = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(text || `HTTP ${resp.status}`);
  }
  return (await resp.json()) as T;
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

  me: (token: string) => request<UserProfile>("/auth/me", token),
  listAgents: (token: string) => request<AgentItem[]>("/agents", token),
  createAgent: (token: string, name: string, systemPrompt: string) =>
    request<AgentItem>("/agents", token, {
      method: "POST",
      body: JSON.stringify({
        name,
        draft_config: { system_prompt: systemPrompt },
      }),
    }),
  listSkills: (token: string) => request<SkillItem[]>("/assets/skills", token),
  listKnowledgeBases: (token: string) =>
    request<KnowledgeBaseItem[]>("/assets/knowledge-bases", token),
  listMCPServers: (token: string) => request<MCPServerItem[]>("/assets/mcp-servers", token),
  listTraces: (token: string) => request<TraceSummary[]>("/observability/traces", token),
  metricsOverview: (token: string) =>
    request<MetricsOverview>("/observability/metrics/overview", token),

  async streamPlaygroundChat(
    token: string,
    agentId: string,
    message: string,
    onEvent: (ev: SSEEvent) => void,
  ): Promise<void> {
    const resp = await fetch(`${API_BASE}/runtime/agents/${agentId}/playground`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ message, stream: true }),
    });
    if (!resp.ok || !resp.body) {
      throw new Error((await resp.text()) || `HTTP ${resp.status}`);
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
