"use client";

import { useCallback, useEffect, useState } from "react";
import {
  athenaApi,
  type AgentItem,
  type KnowledgeBaseItem,
  type MCPServerItem,
  type MetricsOverview,
  type SkillItem,
  type SSEEvent,
  type TraceSummary,
  type UserProfile,
} from "@/lib/api";

type TabKey = "overview" | "agents" | "assets" | "traces";

export default function AthenaConsolePage() {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<UserProfile | null>(null);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<TabKey>("overview");
  const [agents, setAgents] = useState<AgentItem[]>([]);
  const [skills, setSkills] = useState<SkillItem[]>([]);
  const [kbs, setKbs] = useState<KnowledgeBaseItem[]>([]);
  const [mcps, setMcps] = useState<MCPServerItem[]>([]);
  const [traces, setTraces] = useState<TraceSummary[]>([]);
  const [metrics, setMetrics] = useState<MetricsOverview | null>(null);

  // Quick create agent + Playground state
  const [newAgentName, setNewAgentName] = useState("");
  const [newAgentPrompt, setNewAgentPrompt] = useState("You are a helpful Athena ReAct Agent.");
  const [selectedAgentId, setSelectedAgentId] = useState<string>("");
  const [chatInput, setChatInput] = useState("");
  const [chatStreamText, setChatStreamText] = useState("");
  const [toolEvents, setToolEvents] = useState<SSEEvent[]>([]);
  const [streaming, setStreaming] = useState(false);

  const loadWorkspaceData = useCallback(async (jwtToken: string) => {
    const [profile, agentList, skillList, kbList, mcpList, traceList, overview] =
      await Promise.all([
        athenaApi.me(jwtToken),
        athenaApi.listAgents(jwtToken),
        athenaApi.listSkills(jwtToken),
        athenaApi.listKnowledgeBases(jwtToken),
        athenaApi.listMCPServers(jwtToken),
        athenaApi.listTraces(jwtToken),
        athenaApi.metricsOverview(jwtToken),
      ]);
    setUser(profile);
    setAgents(agentList);
    setSkills(skillList);
    setKbs(kbList);
    setMcps(mcpList);
    setTraces(traceList);
    setMetrics(overview);
    if (agentList.length > 0 && !selectedAgentId) {
      setSelectedAgentId(agentList[0].id);
    }
  }, [selectedAgentId]);

  useEffect(() => {
    const saved = window.localStorage.getItem("athena_jwt");
    if (saved) {
      setToken(saved);
      loadWorkspaceData(saved).catch(() => {
        window.localStorage.removeItem("athena_jwt");
        setToken(null);
      });
    }
  }, [loadWorkspaceData]);

  async function handleAuthSubmit(e: React.FormEvent) {
    e.preventDefault();
    setAuthError(null);
    try {
      const res =
        authMode === "register"
          ? await athenaApi.register(email, password, displayName || "Developer")
          : await athenaApi.login(email, password);
      window.localStorage.setItem("athena_jwt", res.access_token);
      setToken(res.access_token);
      setUser(res.user);
      await loadWorkspaceData(res.access_token);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Authentication failed");
    }
  }

  function handleLogout() {
    window.localStorage.removeItem("athena_jwt");
    setToken(null);
    setUser(null);
  }

  async function handleCreateAgent(e: React.FormEvent) {
    e.preventDefault();
    if (!token || !newAgentName.trim()) return;
    const created = await athenaApi.createAgent(token, newAgentName.trim(), newAgentPrompt);
    setNewAgentName("");
    setSelectedAgentId(created.id);
    await loadWorkspaceData(token);
  }

  async function handleSendPlayground(e: React.FormEvent) {
    e.preventDefault();
    if (!token || !selectedAgentId || !chatInput.trim() || streaming) return;
    setStreaming(true);
    setChatStreamText("");
    setToolEvents([]);
    try {
      await athenaApi.streamPlaygroundChat(token, selectedAgentId, chatInput, (ev) => {
        if (ev.event === "token") {
          setChatStreamText((prev) => prev + String(ev.data.delta || ""));
        } else if (ev.event === "tool_call_start" || ev.event === "tool_call_result") {
          setToolEvents((prev) => [...prev, ev]);
        } else if (ev.event === "error") {
          setChatStreamText((prev) => prev + `\n[Error] ${String(ev.data.message || "")}`);
        }
      });
      await loadWorkspaceData(token);
    } catch (err) {
      setChatStreamText(`[Request Error] ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setStreaming(false);
    }
  }

  if (!token) {
    return (
      <main className="flex min-h-screen items-center justify-center p-6">
        <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900/80 p-8 shadow-2xl">
          <div className="mb-6">
            <p className="text-xs font-semibold uppercase tracking-widest text-indigo-400">
              Athena Agent Platform
            </p>
            <h1 className="mt-1 text-2xl font-bold text-white">
              {authMode === "login" ? "登录控制台" : "创建个人工作空间"}
            </h1>
          </div>
          <form onSubmit={handleAuthSubmit} className="space-y-4">
            {authMode === "register" && (
              <input
                type="text"
                placeholder="显示名称"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                required
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white outline-none focus:border-indigo-500"
              />
            )}
            <input
              type="email"
              placeholder="邮箱地址"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white outline-none focus:border-indigo-500"
            />
            <input
              type="password"
              placeholder="密码（至少 6 位）"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={6}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-sm text-white outline-none focus:border-indigo-500"
            />
            {authError && <p className="text-xs text-rose-400">{authError}</p>}
            <button
              type="submit"
              className="w-full rounded-lg bg-indigo-600 py-2.5 text-sm font-semibold text-white transition hover:bg-indigo-500"
            >
              {authMode === "login" ? "登录" : "注册并进入"}
            </button>
          </form>
          <button
            type="button"
            onClick={() => setAuthMode(authMode === "login" ? "register" : "login")}
            className="mt-4 w-full text-center text-xs text-slate-400 hover:text-indigo-300"
          >
            {authMode === "login" ? "还没有账号？立即注册" : "已有账号？返回登录"}
          </button>
        </div>
      </main>
    );
  }

  return (
    <div className="flex min-h-screen">
      <aside className="flex w-60 flex-col border-r border-slate-800 bg-slate-950 p-5">
        <div className="mb-8">
          <div className="text-lg font-bold tracking-tight text-white">Athena</div>
          <div className="text-xs text-slate-400">ReAct Agent Platform</div>
        </div>
        <nav className="flex-1 space-y-1.5 text-sm">
          {(
            [
              ["overview", "监控大盘"],
              ["agents", "Agent 与 Playground"],
              ["assets", "资产中心 (Skills/RAG/MCP)"],
              ["traces", "可观测 Trace"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setActiveTab(key)}
              className={`w-full rounded-lg px-3 py-2 text-left transition ${
                activeTab === key
                  ? "bg-indigo-600/20 font-medium text-indigo-300"
                  : "text-slate-400 hover:bg-slate-900 hover:text-slate-200"
              }`}
            >
              {label}
            </button>
          ))}
        </nav>
        <div className="border-t border-slate-800 pt-4 text-xs text-slate-400">
          <div className="truncate font-medium text-slate-200">{user?.display_name}</div>
          <div className="truncate">{user?.email}</div>
          <button
            type="button"
            onClick={handleLogout}
            className="mt-2 text-rose-400 hover:text-rose-300"
          >
            退出登录
          </button>
        </div>
      </aside>

      <main className="flex-1 overflow-y-auto p-8">
        {activeTab === "overview" && (
          <section className="space-y-6">
            <h2 className="text-xl font-semibold text-white">平台运行概览</h2>
            <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
              <MetricCard label="总请求 (Traces)" value={String(metrics?.total_traces ?? 0)} />
              <MetricCard
                label="错误率"
                value={`${((metrics?.error_rate ?? 0) * 100).toFixed(1)}%`}
              />
              <MetricCard
                label="P95 延迟"
                value={`${metrics?.p95_latency_ms ?? 0} ms`}
              />
              <MetricCard
                label="总 Token 消耗"
                value={String(metrics?.total_tokens ?? 0)}
              />
            </div>
            <div className="grid grid-cols-3 gap-4">
              <MetricCard label="Agents" value={String(agents.length)} />
              <MetricCard label="Skills / 知识库" value={`${skills.length} / ${kbs.length}`} />
              <MetricCard label="Remote MCP" value={String(mcps.length)} />
            </div>
          </section>
        )}

        {activeTab === "agents" && (
          <section className="grid gap-6 lg:grid-cols-2">
            <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/60 p-5">
              <h2 className="text-lg font-semibold text-white">创建与管理 Agent</h2>
              <form onSubmit={handleCreateAgent} className="space-y-3">
                <input
                  value={newAgentName}
                  onChange={(e) => setNewAgentName(e.target.value)}
                  placeholder="Agent 名称"
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
                <textarea
                  value={newAgentPrompt}
                  onChange={(e) => setNewAgentPrompt(e.target.value)}
                  rows={3}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
                <button
                  type="submit"
                  className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-500"
                >
                  新建 Agent
                </button>
              </form>
              <div className="space-y-2 pt-2">
                {agents.map((a) => (
                  <button
                    key={a.id}
                    type="button"
                    onClick={() => setSelectedAgentId(a.id)}
                    className={`w-full rounded-lg border p-3 text-left text-sm ${
                      selectedAgentId === a.id
                        ? "border-indigo-500 bg-indigo-500/10"
                        : "border-slate-800 bg-slate-950/60"
                    }`}
                  >
                    <div className="font-medium text-white">{a.name}</div>
                    <div className="text-xs text-slate-400">{a.id}</div>
                  </button>
                ))}
              </div>
            </div>

            <div className="flex flex-col space-y-4 rounded-xl border border-slate-800 bg-slate-900/60 p-5">
              <h2 className="text-lg font-semibold text-white">流式 Playground</h2>
              <div className="min-h-56 flex-1 space-y-2 rounded-lg border border-slate-800 bg-slate-950 p-4 text-sm">
                {toolEvents.map((ev, idx) => (
                  <div
                    key={idx}
                    className="rounded border border-amber-500/30 bg-amber-500/10 px-2.5 py-1.5 text-xs text-amber-200"
                  >
                    [{ev.event}] {String(ev.data.tool_name || "")} ({String(ev.data.source || "")})
                  </div>
                ))}
                <pre className="whitespace-pre-wrap font-sans text-slate-200">
                  {chatStreamText || "选择左侧 Agent 并发送消息开始 SSE 流式调试..."}
                </pre>
              </div>
              <form onSubmit={handleSendPlayground} className="flex gap-2">
                <input
                  value={chatInput}
                  onChange={(e) => setChatInput(e.target.value)}
                  placeholder="输入测试消息..."
                  className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
                <button
                  type="submit"
                  disabled={streaming || !selectedAgentId}
                  className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
                >
                  {streaming ? "运行中..." : "发送"}
                </button>
              </form>
            </div>
          </section>
        )}

        {activeTab === "assets" && (
          <section className="grid gap-6 lg:grid-cols-3">
            <AssetColumn
              title={`Skills (${skills.length})`}
              items={skills.map((s) => ({ id: s.id, title: s.name, sub: s.slug }))}
            />
            <AssetColumn
              title={`知识库 (${kbs.length})`}
              items={kbs.map((k) => ({ id: k.id, title: k.name, sub: `chunk=${k.chunk_size}` }))}
            />
            <AssetColumn
              title={`MCP Servers (${mcps.length})`}
              items={mcps.map((m) => ({
                id: m.id,
                title: m.name,
                sub: `${m.cached_tools.length} tools`,
              }))}
            />
          </section>
        )}

        {activeTab === "traces" && (
          <section className="space-y-4">
            <h2 className="text-xl font-semibold text-white">最近执行 Trace</h2>
            <div className="overflow-x-auto rounded-xl border border-slate-800">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-900 text-slate-400">
                  <tr>
                    <th className="px-4 py-3">Trace ID</th>
                    <th className="px-4 py-3">来源</th>
                    <th className="px-4 py-3">状态</th>
                    <th className="px-4 py-3">延迟</th>
                    <th className="px-4 py-3">Tokens</th>
                    <th className="px-4 py-3">输入预览（已脱敏）</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800 bg-slate-950/60">
                  {traces.map((t) => (
                    <tr key={t.id}>
                      <td className="px-4 py-2.5 font-mono text-slate-300">{t.id.slice(0, 8)}</td>
                      <td className="px-4 py-2.5">{t.source}</td>
                      <td className="px-4 py-2.5">
                        <span
                          className={t.status === "ok" ? "text-emerald-400" : "text-rose-400"}
                        >
                          {t.status}
                        </span>
                      </td>
                      <td className="px-4 py-2.5">{t.total_latency_ms} ms</td>
                      <td className="px-4 py-2.5">{t.prompt_tokens + t.completion_tokens}</td>
                      <td className="max-w-xs truncate px-4 py-2.5 text-slate-400">
                        {t.input_preview}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}

function MetricCard({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
      <div className="text-xs text-slate-400">{label}</div>
      <div className="mt-2 text-2xl font-bold text-white">{value}</div>
    </div>
  );
}

function AssetColumn({
  title,
  items,
}: {
  title: string;
  items: Array<{ id: string; title: string; sub: string }>;
}) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
      <h3 className="mb-3 text-sm font-semibold text-white">{title}</h3>
      <div className="space-y-2">
        {items.length === 0 ? (
          <p className="text-xs text-slate-500">暂无资产，可通过 API 创建</p>
        ) : (
          items.map((item) => (
            <div key={item.id} className="rounded-lg border border-slate-800 bg-slate-950 p-3">
              <div className="text-sm font-medium text-white">{item.title}</div>
              <div className="text-xs text-slate-400">{item.sub}</div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
