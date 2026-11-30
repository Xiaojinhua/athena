"use client";

import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  athenaApi,
  type AgentItem,
  type KnowledgeBaseItem,
  type MCPServerItem,
  type MetricsOverview,
  type ModelProviderItem,
  type SkillItem,
  type TraceSummary,
  type UserProfile,
} from "@/lib/api";
import {
  DEMO_JWT_STORAGE_KEY,
  getOrCreateDemoClientId,
  parseDemoSwitchFromSearch,
  rotateDemoClientId,
  setDemoUrlSwitch,
} from "@/lib/demo-mode";
import { LOCAL_DEMO_TOKEN, resetLocalDemoSandbox } from "@/lib/demo-sandbox";
import { AgentStudio } from "@/components/AgentStudio";
import { AssetsManager } from "@/components/AssetsManager";
import { CreateAgentModal } from "@/components/CreateAgentModal";
import { ModelProviderModal } from "@/components/ModelProviderModal";

type TabKey = "overview" | "agents" | "assets" | "traces";

function AthenaEmblem({ className = "h-6 w-6" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" fill="none" className={className} aria-hidden="true">
      <rect x="2.5" y="2.5" width="27" height="27" rx="5" stroke="currentColor" strokeOpacity="0.28" />
      <path
        d="M16 6.5L24.5 23.5H19.8L16 15.6L12.2 23.5H7.5L16 6.5Z"
        stroke="#E5A93C"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
      <circle cx="16" cy="21" r="1.5" fill="#2DD4BF" />
    </svg>
  );
}

function NavIcon({ tab }: { tab: TabKey }) {
  if (tab === "agents") {
    return (
      <svg viewBox="0 0 16 16" fill="none" className="h-3.5 w-3.5 shrink-0" aria-hidden="true">
        <rect x="2" y="2" width="5" height="5" rx="1" stroke="currentColor" strokeWidth="1.3" />
        <rect x="9" y="2" width="5" height="5" rx="1" stroke="currentColor" strokeWidth="1.3" />
        <rect x="2" y="9" width="12" height="5" rx="1" stroke="currentColor" strokeWidth="1.3" />
      </svg>
    );
  }
  if (tab === "overview") {
    return (
      <svg viewBox="0 0 16 16" fill="none" className="h-3.5 w-3.5 shrink-0" aria-hidden="true">
        <path d="M2.5 12.5V8.5M6.2 12.5V5.5M9.8 12.5V7M13.5 12.5V3.5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
      </svg>
    );
  }
  if (tab === "assets") {
    return (
      <svg viewBox="0 0 16 16" fill="none" className="h-3.5 w-3.5 shrink-0" aria-hidden="true">
        <path d="M8 2L13.5 5V11L8 14L2.5 11V5L8 2Z" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
        <path d="M2.5 5L8 8L13.5 5M8 8V14" stroke="currentColor" strokeWidth="1.2" />
      </svg>
    );
  }
  return (
    <svg viewBox="0 0 16 16" fill="none" className="h-3.5 w-3.5 shrink-0" aria-hidden="true">
      <path d="M2 8H4.6L6.4 3.5L9.4 12.5L11.3 8H14" stroke="currentColor" strokeWidth="1.35" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export default function AthenaConsolePage() {
  const [booting, setBooting] = useState(true);
  const [demoMode, setDemoMode] = useState(false);
  const [demoKind, setDemoKind] = useState<"backend" | "sandbox" | null>(null);
  const [resettingDemo, setResettingDemo] = useState(false);

  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<UserProfile | null>(null);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<TabKey>("agents");
  const [agents, setAgents] = useState<AgentItem[]>([]);
  const [providers, setProviders] = useState<ModelProviderItem[]>([]);
  const [skills, setSkills] = useState<SkillItem[]>([]);
  const [kbs, setKbs] = useState<KnowledgeBaseItem[]>([]);
  const [mcps, setMcps] = useState<MCPServerItem[]>([]);
  const [traces, setTraces] = useState<TraceSummary[]>([]);
  const [metrics, setMetrics] = useState<MetricsOverview | null>(null);

  const [selectedAgentId, setSelectedAgentId] = useState<string>("");
  const [createAgentOpen, setCreateAgentOpen] = useState(false);
  const [providerModalOpen, setProviderModalOpen] = useState(false);

  const loadWorkspaceData = useCallback(async (jwtToken: string) => {
    const [profile, providerList, agentList, skillList, kbList, mcpList, traceList, overview] =
      await Promise.all([
        athenaApi.me(jwtToken),
        athenaApi.listModelProviders(jwtToken),
        athenaApi.listAgents(jwtToken),
        athenaApi.listSkills(jwtToken),
        athenaApi.listKnowledgeBases(jwtToken),
        athenaApi.listMCPServers(jwtToken),
        athenaApi.listTraces(jwtToken),
        athenaApi.metricsOverview(jwtToken),
      ]);
    setUser(profile);
    setProviders(providerList);
    setAgents(agentList);
    setSkills(skillList);
    setKbs(kbList);
    setMcps(mcpList);
    setTraces(traceList);
    setMetrics(overview);
    setSelectedAgentId((prev) => {
      if (prev && agentList.some((a) => a.id === prev)) return prev;
      return agentList[0]?.id || "";
    });
  }, []);

  const enterDemoSession = useCallback(
    async (forceFreshClient = false) => {
      setAuthError(null);
      const clientId = forceFreshClient ? rotateDemoClientId() : getOrCreateDemoClientId();
      const cachedDemoJwt = !forceFreshClient
        ? window.sessionStorage.getItem(DEMO_JWT_STORAGE_KEY)
        : null;

      if (cachedDemoJwt) {
        try {
          await loadWorkspaceData(cachedDemoJwt);
          setDemoMode(true);
          setDemoKind("backend");
          setToken(cachedDemoJwt);
          return;
        } catch {
          window.sessionStorage.removeItem(DEMO_JWT_STORAGE_KEY);
        }
      }

      try {
        const res = await athenaApi.createDemoSession(clientId);
        window.sessionStorage.setItem(DEMO_JWT_STORAGE_KEY, res.access_token);
        setDemoMode(true);
        setDemoKind("backend");
        setToken(res.access_token);
        setUser(res.user);
        await loadWorkspaceData(res.access_token);
      } catch (err) {
        if (err instanceof ApiError && err.status === 403) {
          setDemoMode(false);
          setDemoKind(null);
          setToken(null);
          setAuthError("体验模式已被服务端管理员关闭（ENABLE_DEMO_MODE=false），请使用正式账号登录。");
          return;
        }
        // Backend offline or unreachable (network error / 502 / 503 / 504): fall back to local sandbox
        if (forceFreshClient) {
          resetLocalDemoSandbox();
        }
        setDemoMode(true);
        setDemoKind("sandbox");
        setToken(LOCAL_DEMO_TOKEN);
        await loadWorkspaceData(LOCAL_DEMO_TOKEN);
      }
    },
    [loadWorkspaceData],
  );

  const bootstrapFromUrlAndStorage = useCallback(async () => {
    setBooting(true);
    try {
      const isDemo = parseDemoSwitchFromSearch(window.location.search);
      if (isDemo) {
        await enterDemoSession(false);
        return;
      }

      setDemoMode(false);
      setDemoKind(null);
      const saved = window.localStorage.getItem("athena_jwt");
      if (saved) {
        try {
          await loadWorkspaceData(saved);
          setToken(saved);
        } catch {
          window.localStorage.removeItem("athena_jwt");
          setToken(null);
        }
      } else {
        setToken(null);
        setUser(null);
      }
    } finally {
      setBooting(false);
    }
  }, [enterDemoSession, loadWorkspaceData]);

  useEffect(() => {
    bootstrapFromUrlAndStorage();
    const handlePopState = () => {
      bootstrapFromUrlAndStorage();
    };
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, [bootstrapFromUrlAndStorage]);

  async function handleEnableDemoFromLogin() {
    setDemoUrlSwitch(true);
    setBooting(true);
    try {
      await enterDemoSession(false);
    } finally {
      setBooting(false);
    }
  }

  async function handleResetDemo() {
    setResettingDemo(true);
    try {
      setSelectedAgentId("");
      await enterDemoSession(true);
    } finally {
      setResettingDemo(false);
    }
  }

  async function handleExitDemo() {
    setDemoUrlSwitch(false);
    window.sessionStorage.removeItem(DEMO_JWT_STORAGE_KEY);
    setDemoMode(false);
    setDemoKind(null);
    setSelectedAgentId("");
    const saved = window.localStorage.getItem("athena_jwt");
    if (saved) {
      setBooting(true);
      try {
        await loadWorkspaceData(saved);
        setToken(saved);
      } catch {
        window.localStorage.removeItem("athena_jwt");
        setToken(null);
        setUser(null);
      } finally {
        setBooting(false);
      }
    } else {
      setToken(null);
      setUser(null);
    }
  }

  async function handleAuthSubmit(e: React.FormEvent) {
    e.preventDefault();
    setAuthError(null);
    try {
      const res =
        authMode === "register"
          ? await athenaApi.register(email, password, displayName || "Developer")
          : await athenaApi.login(email, password);
      window.localStorage.setItem("athena_jwt", res.access_token);
      setDemoMode(false);
      setDemoKind(null);
      setToken(res.access_token);
      setUser(res.user);
      await loadWorkspaceData(res.access_token);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Authentication failed");
    }
  }

  function handleLogout() {
    if (demoMode) {
      handleExitDemo();
      return;
    }
    window.localStorage.removeItem("athena_jwt");
    setToken(null);
    setUser(null);
  }

  if (booting) {
    return (
      <main className="bg-observatory-grid flex min-h-screen items-center justify-center p-6">
        <div className="panel-surface flex items-center gap-3 rounded-xl px-5 py-3.5">
          <AthenaEmblem className="h-6 w-6 text-zinc-200" />
          <div>
            <div className="font-mono-tech text-[11px] tracking-[0.16em] text-amber-300">
              INITIALIZING OBSERVATORY
            </div>
            <div className="text-xs text-zinc-400">正在检查会话状态与体验开关...</div>
          </div>
        </div>
      </main>
    );
  }

  if (!token) {
    return (
      <main className="bg-observatory-grid flex min-h-screen flex-col justify-between p-6 lg:p-12">
        <div className="mx-auto flex w-full max-w-6xl items-center justify-between border-b border-white/[0.07] pb-4">
          <div className="flex items-center gap-3">
            <AthenaEmblem className="h-8 w-8 text-zinc-200" />
            <div>
              <div className="font-display text-xl text-white">Athena</div>
              <div className="font-mono-tech text-[10px] tracking-[0.2em] text-zinc-500">
                PRECISION AGENT OBSERVATORY
              </div>
            </div>
          </div>
          <span className="font-mono-tech rounded border border-white/10 bg-[#111114] px-2.5 py-1 text-[11px] text-zinc-400">
            V1 // MULTI-TENANT RUNTIME
          </span>
        </div>

        <div className="mx-auto my-10 grid w-full max-w-6xl items-center gap-12 lg:grid-cols-12">
          <div className="space-y-6 lg:col-span-7">
            <div className="inline-flex items-center gap-2 rounded-full border border-amber-400/25 bg-amber-400/10 px-3 py-1">
              <span className="h-1.5 w-1.5 rounded-full bg-teal-400" />
              <span className="font-mono-tech text-[11px] text-amber-200">
                STATELESS REACT ENGINE READY
              </span>
            </div>
            <h1 className="font-display text-4xl leading-[1.12] text-white sm:text-5xl">
              精密编排、容灾路由与
              <br />
              毫秒级可观测的 Agent 底座
            </h1>
            <p className="max-w-xl text-sm leading-relaxed text-zinc-400">
              将 Prompt 版本控制、多模型自动降级、Skills 渐进式披露、混合 RAG 检索与 Remote MCP 工具调度统一于同一工作台，并原生兼容 OpenAI Chat Completions 协议。
            </p>
            <div className="grid max-w-lg grid-cols-3 gap-3 pt-2">
              <div className="panel-surface rounded-lg p-3">
                <div className="font-mono-tech text-[10px] text-zinc-500">ENGINE</div>
                <div className="font-mono-tech mt-1 text-xs font-medium text-zinc-200">
                  native_react
                </div>
              </div>
              <div className="panel-surface rounded-lg p-3">
                <div className="font-mono-tech text-[10px] text-zinc-500">ISOLATION</div>
                <div className="font-mono-tech mt-1 text-xs font-medium text-teal-300">
                  tenant_scoped
                </div>
              </div>
              <div className="panel-surface rounded-lg p-3">
                <div className="font-mono-tech text-[10px] text-zinc-500">STREAM</div>
                <div className="font-mono-tech mt-1 text-xs font-medium text-amber-300">
                  SSE / OAI-API
                </div>
              </div>
            </div>
          </div>

          <div className="panel-surface animate-reveal rounded-2xl p-8 shadow-2xl lg:col-span-5">
            <div className="mb-6 border-b border-white/[0.07] pb-4">
              <p className="font-mono-tech text-[10px] tracking-[0.2em] text-amber-400/90">
                CONSOLE ACCESS
              </p>
              <h2 className="font-display mt-1 text-2xl text-white">
                {authMode === "login" ? "登录控制台" : "创建租户工作空间"}
              </h2>
            </div>
            <form onSubmit={handleAuthSubmit} className="space-y-4">
              {authMode === "register" && (
                <div>
                  <label className="mb-1.5 block text-xs text-zinc-400">显示名称</label>
                  <input
                    type="text"
                    placeholder="Developer / Team"
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    required
                    className="well-surface w-full rounded-lg px-3.5 py-2.5 text-sm text-white placeholder:text-zinc-600 focus:border-amber-400/60"
                  />
                </div>
              )}
              <div>
                <label className="mb-1.5 block text-xs text-zinc-400">邮箱地址</label>
                <input
                  type="email"
                  placeholder="name@company.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  className="well-surface w-full rounded-lg px-3.5 py-2.5 text-sm text-white placeholder:text-zinc-600 focus:border-amber-400/60"
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs text-zinc-400">访问密码</label>
                <input
                  type="password"
                  placeholder="至少 6 位字符"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  minLength={6}
                  className="well-surface w-full rounded-lg px-3.5 py-2.5 text-sm text-white placeholder:text-zinc-600 focus:border-amber-400/60"
                />
              </div>
              {authError && (
                <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                  {authError}
                </div>
              )}
              <button type="submit" className="btn-gold w-full rounded-lg py-2.5 text-sm">
                {authMode === "login" ? "进入工作台" : "注册并初始化空间"}
              </button>
            </form>
            <button
              type="button"
              onClick={() => setAuthMode(authMode === "login" ? "register" : "login")}
              className="mt-5 w-full text-center text-xs text-zinc-400 transition hover:text-amber-300"
            >
              {authMode === "login" ? "还没有账号？创建新工作空间" : "已有账号？返回登录"}
            </button>

            <div className="mt-4 border-t border-white/[0.06] pt-4">
              <button
                type="button"
                onClick={handleEnableDemoFromLogin}
                className="flex w-full items-center justify-between rounded-lg border border-amber-400/25 bg-amber-400/[0.06] px-3.5 py-2 text-xs text-amber-200 transition hover:border-amber-400/45 hover:bg-amber-400/12"
              >
                <span>开启免登录体验版</span>
                <span className="font-mono-tech text-[10px] text-amber-400">?demo=1 →</span>
              </button>
            </div>
          </div>
        </div>

        <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-2 border-t border-white/[0.06] pt-4 text-[11px] text-zinc-500">
          <span className="font-mono-tech">ATHENA AGENT PLATFORM</span>
          <span className="font-mono-tech">AES-GCM CREDENTIALS · HYBRID RAG · MCP CIRCUIT BREAKER</span>
        </div>
      </main>
    );
  }

  return (
    <div className="flex min-h-screen bg-[#09090b] text-zinc-100">
      <aside className="flex w-60 shrink-0 flex-col border-r border-white/[0.07] bg-[#0b0b0e] p-4">
        <div className="mb-6 flex items-center gap-2.5 px-1">
          <AthenaEmblem className="h-7 w-7 text-zinc-200" />
          <div>
            <div className="font-display text-xl leading-none text-white">Athena</div>
            <div className="font-mono-tech mt-0.5 text-[9px] tracking-[0.18em] text-zinc-500">
              ATHENA // OS
            </div>
          </div>
        </div>

        <button
          type="button"
          onClick={() => setCreateAgentOpen(true)}
          className="btn-gold mb-5 flex w-full items-center justify-center gap-1.5 rounded-lg py-2 text-xs"
        >
          <span className="text-sm leading-none">+</span>
          <span>新建 Agent</span>
        </button>

        <div className="font-mono-tech mb-2 px-2 text-[10px] tracking-[0.16em] text-zinc-500">
          WORKSPACE
        </div>

        <nav className="flex-1 space-y-1 text-xs">
          {(
            [
              ["agents", "Agent 编排工作台"],
              ["overview", "监控大盘"],
              ["assets", "资产中心 (Skills/RAG/MCP)"],
              ["traces", "可观测 Trace"],
            ] as const
          ).map(([key, label]) => {
            const active = activeTab === key;
            return (
              <button
                key={key}
                type="button"
                onClick={() => setActiveTab(key)}
                className={`relative flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left transition ${
                  active
                    ? "bg-white/[0.06] font-medium text-white"
                    : "text-zinc-400 hover:bg-white/[0.03] hover:text-zinc-200"
                }`}
              >
                {active && (
                  <span className="absolute top-1.5 bottom-1.5 left-0 w-0.5 rounded-r bg-[#e5a93c]" />
                )}
                <span className={active ? "text-[#e5a93c]" : "text-zinc-500"}>
                  <NavIcon tab={key} />
                </span>
                <span className="truncate">{label}</span>
              </button>
            );
          })}
        </nav>

        <div className="mb-3 space-y-2">
          <button
            type="button"
            onClick={() => setProviderModalOpen(true)}
            className="panel-surface flex w-full items-center justify-between rounded-lg px-3 py-2 text-xs text-zinc-300 transition hover:border-amber-400/40 hover:text-white"
          >
            <span className="flex items-center gap-2">
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  providers.length > 0 ? "bg-teal-400" : "bg-amber-400"
                }`}
              />
              <span>模型供应商</span>
            </span>
            <span className="font-mono-tech rounded bg-white/[0.06] px-1.5 py-0.5 text-[10px] text-amber-300">
              {providers.length}
            </span>
          </button>
        </div>

        <div className="border-t border-white/[0.07] pt-3.5 text-xs">
          <div className="truncate font-medium text-zinc-200">{user?.display_name}</div>
          <div className="font-mono-tech truncate text-[11px] text-zinc-500">{user?.email}</div>
          <button
            type="button"
            onClick={handleLogout}
            className="mt-2 text-[11px] text-rose-400/90 transition hover:text-rose-300"
          >
            {demoMode ? "退出体验模式" : "退出登录"}
          </button>
        </div>
      </aside>

      <main className="bg-observatory-grid flex-1 overflow-y-auto p-5 lg:p-6">
        {demoMode && (
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-400/30 bg-amber-400/[0.07] px-4 py-2.5">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="font-mono-tech rounded border border-amber-400/40 bg-amber-400/15 px-2 py-0.5 text-[10px] font-semibold tracking-wider text-amber-200">
                TRIAL MODE // ?demo=1
              </span>
              <span className="text-xs text-zinc-200">
                当前为免登录体验版，已预置示例 Agent、Skill、知识库与内置推理网关
              </span>
              <span
                className={`font-mono-tech rounded-full px-2 py-0.5 text-[10px] ${
                  demoKind === "backend"
                    ? "border border-teal-400/35 bg-teal-400/10 text-teal-300"
                    : "border border-sky-400/35 bg-sky-400/10 text-sky-300"
                }`}
              >
                {demoKind === "backend" ? "云端独立访客舱" : "本地离线沙箱"}
              </span>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={resettingDemo}
                onClick={handleResetDemo}
                className="rounded-lg border border-white/10 bg-black/30 px-2.5 py-1 text-[11px] text-zinc-300 transition hover:border-amber-400/45 hover:text-white disabled:opacity-50"
              >
                {resettingDemo ? "重置中..." : "重置体验数据"}
              </button>
              <button
                type="button"
                onClick={handleExitDemo}
                className="rounded-lg border border-amber-400/35 bg-amber-400/12 px-2.5 py-1 text-[11px] font-medium text-amber-200 transition hover:bg-amber-400/20"
              >
                退出体验 · 正式登录
              </button>
            </div>
          </div>
        )}
        {activeTab === "overview" && (
          <section className="animate-reveal mx-auto max-w-7xl space-y-6">
            <div className="flex flex-wrap items-end justify-between gap-4 border-b border-white/[0.07] pb-4">
              <div>
                <div className="font-mono-tech text-[10px] tracking-[0.2em] text-amber-400/90">
                  TELEMETRY // OVERVIEW
                </div>
                <h2 className="font-display mt-1 text-3xl text-white">平台运行概览</h2>
                <p className="mt-1 text-xs text-zinc-400">
                  实时汇总多租户请求吞吐、P95 延迟分布、Token 消耗与底层资产规模
                </p>
              </div>
              <div className="flex gap-2.5">
                <button
                  type="button"
                  onClick={() => setProviderModalOpen(true)}
                  className="panel-surface rounded-lg px-3.5 py-2 text-xs text-zinc-200 transition hover:border-white/20 hover:text-white"
                >
                  配置模型供应商 ({providers.length})
                </button>
                <button
                  type="button"
                  onClick={() => setCreateAgentOpen(true)}
                  className="btn-gold rounded-lg px-4 py-2 text-xs"
                >
                  + 创建 Agent
                </button>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
              <MetricCard
                index="01"
                tag="TOTAL TRACES"
                label="总请求数"
                value={String(metrics?.total_traces ?? 0)}
              />
              <MetricCard
                index="02"
                tag="ERROR RATE"
                label="错误率"
                value={`${((metrics?.error_rate ?? 0) * 100).toFixed(1)}%`}
                accent={metrics && metrics.error_rate > 0 ? "rose" : "teal"}
              />
              <MetricCard
                index="03"
                tag="P95 LATENCY"
                label="P95 延迟"
                value={`${metrics?.p95_latency_ms ?? 0} ms`}
              />
              <MetricCard
                index="04"
                tag="TOKEN VOLUME"
                label="总 Token 消耗"
                value={String(metrics?.total_tokens ?? 0)}
              />
            </div>

            <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
              <MetricCard
                index="05"
                tag="PROVIDERS"
                label="已接入模型供应商"
                value={String(providers.length)}
                accent={providers.length > 0 ? "teal" : "gold"}
              />
              <MetricCard
                index="06"
                tag="AGENTS"
                label="编排 Agents"
                value={String(agents.length)}
              />
              <MetricCard
                index="07"
                tag="SKILLS / RAG"
                label="Skills / 知识库"
                value={`${skills.length} / ${kbs.length}`}
              />
              <MetricCard
                index="08"
                tag="REMOTE MCP"
                label="MCP Servers"
                value={String(mcps.length)}
              />
            </div>
          </section>
        )}

        {activeTab === "agents" && (
          <AgentStudio
            token={token}
            agents={agents}
            providers={providers}
            skills={skills}
            knowledgeBases={kbs}
            mcpServers={mcps}
            selectedAgentId={selectedAgentId}
            onSelectAgent={setSelectedAgentId}
            onOpenCreateAgent={() => setCreateAgentOpen(true)}
            onOpenProviders={() => setProviderModalOpen(true)}
            onJumpToAssetsTab={() => setActiveTab("assets")}
            onRefreshWorkspace={() => loadWorkspaceData(token)}
          />
        )}

        {activeTab === "assets" && (
          <AssetsManager
            token={token}
            skills={skills}
            knowledgeBases={kbs}
            mcpServers={mcps}
            onRefresh={() => loadWorkspaceData(token)}
          />
        )}

        {activeTab === "traces" && (
          <section className="animate-reveal mx-auto max-w-7xl space-y-4">
            <div className="flex flex-wrap items-end justify-between gap-3 border-b border-white/[0.07] pb-4">
              <div>
                <div className="font-mono-tech text-[10px] tracking-[0.2em] text-amber-400/90">
                  OBSERVABILITY // TRACE STREAM
                </div>
                <h2 className="font-display mt-1 text-3xl text-white">可观测执行 Trace</h2>
              </div>
              <span className="font-mono-tech rounded border border-white/10 bg-[#111114] px-2.5 py-1 text-[11px] text-zinc-400">
                RECORDS: {traces.length}
              </span>
            </div>

            <div className="panel-surface overflow-x-auto rounded-xl">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-white/[0.07] bg-white/[0.02] text-[11px] text-zinc-400">
                  <tr>
                    <th className="font-mono-tech px-4 py-3 font-medium">TRACE ID</th>
                    <th className="font-mono-tech px-4 py-3 font-medium">SOURCE</th>
                    <th className="font-mono-tech px-4 py-3 font-medium">STATUS</th>
                    <th className="font-mono-tech px-4 py-3 text-right font-medium">LATENCY</th>
                    <th className="font-mono-tech px-4 py-3 text-right font-medium">TOKENS</th>
                    <th className="px-4 py-3 font-medium">输入预览（已脱敏）</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.05]">
                  {traces.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="px-4 py-10 text-center text-xs text-zinc-500">
                        暂无执行 Trace，前往「Agent 编排工作台」发起一次 Playground 调试即可生成观测记录。
                      </td>
                    </tr>
                  ) : (
                    traces.map((t) => (
                      <tr key={t.id} className="transition hover:bg-white/[0.02]">
                        <td className="font-mono-tech px-4 py-2.5 text-zinc-300">
                          {t.id.slice(0, 8)}
                        </td>
                        <td className="px-4 py-2.5">
                          <span className="font-mono-tech rounded border border-white/10 bg-white/[0.03] px-1.5 py-0.5 text-[10px] text-zinc-300">
                            {t.source}
                          </span>
                        </td>
                        <td className="px-4 py-2.5">
                          <span
                            className={`font-mono-tech inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[10px] ${
                              t.status === "ok"
                                ? "border border-teal-400/30 bg-teal-400/10 text-teal-300"
                                : "border border-rose-500/30 bg-rose-500/10 text-rose-300"
                            }`}
                          >
                            <span
                              className={`h-1.5 w-1.5 rounded-full ${
                                t.status === "ok" ? "bg-teal-400" : "bg-rose-400"
                              }`}
                            />
                            {t.status.toUpperCase()}
                          </span>
                        </td>
                        <td className="font-mono-tech px-4 py-2.5 text-right text-zinc-200">
                          {t.total_latency_ms} ms
                        </td>
                        <td className="font-mono-tech px-4 py-2.5 text-right text-zinc-300">
                          {t.prompt_tokens + t.completion_tokens}
                        </td>
                        <td className="max-w-xs truncate px-4 py-2.5 text-zinc-400">
                          {t.input_preview}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </main>

      {/* Modals */}
      <CreateAgentModal
        open={createAgentOpen}
        token={token}
        providers={providers}
        skills={skills}
        knowledgeBases={kbs}
        mcpServers={mcps}
        onClose={() => setCreateAgentOpen(false)}
        onOpenProviders={() => setProviderModalOpen(true)}
        onCreated={async (created) => {
          setSelectedAgentId(created.id);
          setActiveTab("agents");
          await loadWorkspaceData(token);
        }}
      />

      <ModelProviderModal
        open={providerModalOpen}
        token={token}
        providers={providers}
        onClose={() => setProviderModalOpen(false)}
        onChanged={async () => {
          await loadWorkspaceData(token);
        }}
      />
    </div>
  );
}

function MetricCard({
  index,
  tag,
  label,
  value,
  accent,
}: {
  index: string;
  tag: string;
  label: string;
  value: string;
  accent?: "teal" | "gold" | "rose";
}) {
  const valueColor =
    accent === "teal"
      ? "text-teal-300"
      : accent === "rose"
        ? "text-rose-300"
        : accent === "gold"
          ? "text-amber-300"
          : "text-white";
  return (
    <div className="panel-surface relative overflow-hidden rounded-xl p-5">
      <div className="flex items-center justify-between">
        <span className="font-mono-tech text-[10px] tracking-[0.14em] text-zinc-500">
          {index} // {tag}
        </span>
        <span className="h-1.5 w-1.5 rounded-full bg-white/15" />
      </div>
      <div className={`font-display tabular-nums mt-3 text-3xl ${valueColor}`}>{value}</div>
      <div className="mt-1 text-xs text-zinc-400">{label}</div>
    </div>
  );
}
