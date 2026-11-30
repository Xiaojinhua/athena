"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  athenaApi,
  type AgentDraftConfig,
  type AgentItem,
  type ApiKeyCreateResponse,
  type ApiKeyItem,
  type FallbackModelTarget,
  type KnowledgeBaseItem,
  type MCPServerItem,
  type ModelProviderItem,
  type PromptVariableSpec,
  type PromptVersionItem,
  type ReleaseItem,
  type SkillItem,
} from "@/lib/api";
import {
  estimatePromptTokens,
  extractPromptVariables,
  normalizeDraftConfig,
  PROMPT_SNIPPETS,
} from "@/lib/agent-presets";
import { AgentPlayground } from "@/components/AgentPlayground";

type StudioTab = "prompt" | "model" | "assets" | "release";

interface AgentStudioProps {
  token: string;
  agents: AgentItem[];
  providers: ModelProviderItem[];
  skills: SkillItem[];
  knowledgeBases: KnowledgeBaseItem[];
  mcpServers: MCPServerItem[];
  selectedAgentId: string;
  onSelectAgent: (id: string) => void;
  onOpenCreateAgent: () => void;
  onOpenProviders: () => void;
  onJumpToAssetsTab: () => void;
  onRefreshWorkspace: () => Promise<void>;
}

const MAX_TOKEN_PRESETS = [1024, 2048, 4096, 8192, 16384, 32768];

export function AgentStudio({
  token,
  agents,
  providers,
  skills,
  knowledgeBases,
  mcpServers,
  selectedAgentId,
  onSelectAgent,
  onOpenCreateAgent,
  onOpenProviders,
  onJumpToAssetsTab,
  onRefreshWorkspace,
}: AgentStudioProps) {
  const [searchQuery, setSearchQuery] = useState("");
  const [studioTab, setStudioTab] = useState<StudioTab>("prompt");

  const activeAgent = useMemo(
    () => agents.find((a) => a.id === selectedAgentId) || agents[0] || null,
    [agents, selectedAgentId],
  );

  const [editName, setEditName] = useState("");
  const [editDesc, setEditDesc] = useState("");
  const [draft, setDraft] = useState<AgentDraftConfig>(() => normalizeDraftConfig(null));
  const [savedSnapshotJson, setSavedSnapshotJson] = useState("");

  const [promptExpanded, setPromptExpanded] = useState(false);
  const [newQuestionInput, setNewQuestionInput] = useState("");
  const [newVarNameInput, setNewVarNameInput] = useState("");
  const [commitMessage, setCommitMessage] = useState("");
  const [promptVersions, setPromptVersions] = useState<PromptVersionItem[]>([]);
  const [previewPromptId, setPreviewPromptId] = useState<string | null>(null);

  const [releases, setReleases] = useState<ReleaseItem[]>([]);
  const [releaseVersionInput, setReleaseVersionInput] = useState("v1.0.0");
  const [selectedPromptVerId, setSelectedPromptVerId] = useState<string>("");
  const [apiKeys, setApiKeys] = useState<ApiKeyItem[]>([]);
  const [newKeyName, setNewKeyName] = useState("studio-sdk-key");
  const [createdKeySecret, setCreatedKeySecret] = useState<ApiKeyCreateResponse | null>(null);
  const [copiedLabel, setCopiedLabel] = useState<string | null>(null);

  const [saving, setSaving] = useState(false);
  const [savingPromptVer, setSavingPromptVer] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [syncingMcpId, setSyncingMcpId] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  useEffect(() => {
    if (!activeAgent) return;
    const normalized = normalizeDraftConfig(activeAgent.draft_config);
    setEditName(activeAgent.name);
    setEditDesc(activeAgent.description || "");
    setDraft(normalized);
    setSavedSnapshotJson(
      JSON.stringify({
        name: activeAgent.name,
        description: activeAgent.description || "",
        draft: normalized,
      }),
    );
    setNotice(null);
    setPreviewPromptId(null);
  }, [activeAgent]);

  const loadAgentHistory = useCallback(
    async (agentId: string) => {
      try {
        const [pvs, rels, keys] = await Promise.all([
          athenaApi.listPromptVersions(token, agentId),
          athenaApi.listReleases(token, agentId),
          athenaApi.listApiKeys(token),
        ]);
        setPromptVersions(pvs);
        setReleases(rels);
        setApiKeys(keys);
        if (rels.length > 0) {
          const nextNum = rels.length + 1;
          setReleaseVersionInput(`v1.0.${nextNum - 1}`);
        } else {
          setReleaseVersionInput("v1.0.0");
        }
      } catch {
        // non-blocking
      }
    },
    [token],
  );

  useEffect(() => {
    if (!activeAgent) return;
    loadAgentHistory(activeAgent.id);
  }, [activeAgent?.id, loadAgentHistory, activeAgent]);

  const currentSnapshotJson = useMemo(
    () =>
      JSON.stringify({
        name: editName,
        description: editDesc,
        draft,
      }),
    [editName, editDesc, draft],
  );
  const isDirty = Boolean(activeAgent && currentSnapshotJson !== savedSnapshotJson);

  const detectedVariables = useMemo(
    () => extractPromptVariables(draft.system_prompt),
    [draft.system_prompt],
  );

  const primaryProvider = useMemo(
    () => providers.find((p) => p.id === draft.model_provider_id) || null,
    [providers, draft.model_provider_id],
  );

  const filteredAgents = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return agents;
    return agents.filter(
      (a) =>
        a.name.toLowerCase().includes(q) ||
        (a.description || "").toLowerCase().includes(q) ||
        String(a.draft_config?.model_name || "")
          .toLowerCase()
          .includes(q),
    );
  }, [agents, searchQuery]);

  const saveDraft = useCallback(async (): Promise<boolean> => {
    if (!activeAgent) return false;
    if (!editName.trim()) {
      setNotice({ type: "err", text: "Agent 名称不能为空" });
      return false;
    }

    const syncedVars: Record<string, PromptVariableSpec> = {};
    for (const v of detectedVariables) {
      syncedVars[v] = draft.variables_schema[v] ?? {
        description: "",
        default_value: "",
        required: false,
      };
    }

    const sanitizedDraft: AgentDraftConfig = {
      ...draft,
      model_provider_id:
        draft.model_provider_id && draft.model_provider_id.trim()
          ? draft.model_provider_id
          : null,
      model_name: draft.model_name.trim() || "gpt-4o-mini",
      fallback_models: draft.fallback_models.filter(
        (fb) => fb.model_provider_id.trim() && fb.model_name.trim(),
      ),
      variables_schema: syncedVars,
    };

    setSaving(true);
    setNotice(null);
    try {
      const updated = await athenaApi.updateAgent(token, activeAgent.id, {
        name: editName.trim(),
        description: editDesc.trim(),
        draft_config: sanitizedDraft,
      });
      const normalized = normalizeDraftConfig(updated.draft_config);
      setDraft(normalized);
      setSavedSnapshotJson(
        JSON.stringify({
          name: updated.name,
          description: updated.description || "",
          draft: normalized,
        }),
      );
      await onRefreshWorkspace();
      setNotice({ type: "ok", text: "草稿配置已保存" });
      return true;
    } catch (err) {
      setNotice({
        type: "err",
        text: err instanceof Error ? err.message : "保存草稿失败",
      });
      return false;
    } finally {
      setSaving(false);
    }
  }, [activeAgent, editName, editDesc, draft, detectedVariables, token, onRefreshWorkspace]);

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
        if (!activeAgent) return;
        e.preventDefault();
        saveDraft();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activeAgent, saveDraft]);

  function updateDraft(patch: Partial<AgentDraftConfig>) {
    setDraft((prev) => ({ ...prev, ...patch }));
  }

  function updateVariableSpec(varName: string, patch: Partial<PromptVariableSpec>) {
    setDraft((prev) => ({
      ...prev,
      variables_schema: {
        ...prev.variables_schema,
        [varName]: {
          ...(prev.variables_schema[varName] ?? {
            description: "",
            default_value: "",
            required: false,
          }),
          ...patch,
        },
      },
    }));
  }

  function insertPromptVariable() {
    const clean = newVarNameInput.trim().replace(/[^a-zA-Z0-9_]/g, "_");
    if (!clean) return;
    const tokenText = `{{${clean}}}`;
    setDraft((prev) => ({
      ...prev,
      system_prompt: prev.system_prompt
        ? `${prev.system_prompt}${prev.system_prompt.endsWith("\n") ? "" : " "}${tokenText}`
        : tokenText,
    }));
    setNewVarNameInput("");
  }

  function appendSnippet(content: string) {
    setDraft((prev) => ({
      ...prev,
      system_prompt: prev.system_prompt.trim()
        ? `${prev.system_prompt.trim()}\n\n${content}`
        : content,
    }));
  }

  function addSuggestedQuestion() {
    const q = newQuestionInput.trim();
    if (!q) return;
    if (!draft.suggested_questions.includes(q)) {
      updateDraft({ suggested_questions: [...draft.suggested_questions, q] });
    }
    setNewQuestionInput("");
  }

  function addFallbackRow() {
    const defaultPid = providers[0]?.id || "";
    const defaultModel = providers[0]?.default_models[0] || "";
    updateDraft({
      fallback_models: [
        ...draft.fallback_models,
        { model_provider_id: defaultPid, model_name: defaultModel },
      ],
    });
  }

  function updateFallbackRow(index: number, patch: Partial<FallbackModelTarget>) {
    const next = draft.fallback_models.map((item, idx) =>
      idx === index ? { ...item, ...patch } : item,
    );
    updateDraft({ fallback_models: next });
  }

  function moveFallbackRow(index: number, direction: -1 | 1) {
    const target = index + direction;
    if (target < 0 || target >= draft.fallback_models.length) return;
    const next = [...draft.fallback_models];
    const [removed] = next.splice(index, 1);
    next.splice(target, 0, removed);
    updateDraft({ fallback_models: next });
  }

  function toggleAssetId(
    field: "skill_ids" | "knowledge_base_ids" | "mcp_server_ids",
    id: string,
  ) {
    const current = draft[field];
    const next = current.includes(id)
      ? current.filter((item) => item !== id)
      : [...current, id];
    updateDraft({ [field]: next });
  }

  async function handleSavePromptVersion() {
    if (!activeAgent || !draft.system_prompt.trim()) return;
    setSavingPromptVer(true);
    setNotice(null);
    try {
      const syncedVars: Record<string, PromptVariableSpec> = {};
      for (const v of detectedVariables) {
        syncedVars[v] = draft.variables_schema[v] ?? {
          description: "",
          default_value: "",
          required: false,
        };
      }
      await athenaApi.createPromptVersion(token, activeAgent.id, {
        system_prompt: draft.system_prompt,
        variables_schema: syncedVars,
        commit_message: commitMessage.trim() || `Prompt update (${new Date().toLocaleTimeString()})`,
      });
      setCommitMessage("");
      await loadAgentHistory(activeAgent.id);
      await onRefreshWorkspace();
      setNotice({ type: "ok", text: "已保存新的 Prompt 版本快照" });
    } catch (err) {
      setNotice({
        type: "err",
        text: err instanceof Error ? err.message : "保存 Prompt 版本失败",
      });
    } finally {
      setSavingPromptVer(false);
    }
  }

  async function handlePublishRelease() {
    if (!activeAgent) return;
    if (!releaseVersionInput.trim()) {
      setNotice({ type: "err", text: "请填写发布版本号，例如 v1.0.0" });
      return;
    }
    if (isDirty) {
      const savedOk = await saveDraft();
      if (!savedOk) return;
    }
    setPublishing(true);
    setNotice(null);
    try {
      await athenaApi.publishRelease(token, activeAgent.id, {
        release_version: releaseVersionInput.trim(),
        prompt_version_id: selectedPromptVerId || null,
      });
      await loadAgentHistory(activeAgent.id);
      await onRefreshWorkspace();
      setNotice({ type: "ok", text: `版本 ${releaseVersionInput.trim()} 已发布上线` });
    } catch (err) {
      setNotice({
        type: "err",
        text: err instanceof Error ? err.message : "发布版本失败",
      });
    } finally {
      setPublishing(false);
    }
  }

  async function handleDeleteAgent() {
    if (!activeAgent) return;
    if (!window.confirm(`确认删除 Agent「${activeAgent.name}」吗？`)) return;
    setDeleting(true);
    try {
      await athenaApi.deleteAgent(token, activeAgent.id);
      const remaining = agents.filter((a) => a.id !== activeAgent.id);
      onSelectAgent(remaining[0]?.id || "");
      await onRefreshWorkspace();
    } catch (err) {
      setNotice({
        type: "err",
        text: err instanceof Error ? err.message : "删除 Agent 失败",
      });
    } finally {
      setDeleting(false);
    }
  }

  async function handleSyncMcp(serverId: string) {
    setSyncingMcpId(serverId);
    try {
      await athenaApi.syncMCPServer(token, serverId);
      await onRefreshWorkspace();
      setNotice({ type: "ok", text: "MCP 工具列表同步完成" });
    } catch (err) {
      setNotice({
        type: "err",
        text: err instanceof Error ? err.message : "同步 MCP 工具失败",
      });
    } finally {
      setSyncingMcpId(null);
    }
  }

  async function handleCreateApiKey() {
    if (!newKeyName.trim()) return;
    try {
      const created = await athenaApi.createApiKey(token, newKeyName.trim());
      setCreatedKeySecret(created);
      setNewKeyName("prod-sdk-key");
      const keys = await athenaApi.listApiKeys(token);
      setApiKeys(keys);
    } catch (err) {
      setNotice({
        type: "err",
        text: err instanceof Error ? err.message : "创建 API Key 失败",
      });
    }
  }

  function copySnippet(label: string, text: string) {
    navigator.clipboard.writeText(text).then(() => {
      setCopiedLabel(label);
      setTimeout(() => setCopiedLabel(null), 1800);
    });
  }

  const origin =
    typeof window !== "undefined" ? window.location.origin : "http://127.0.0.1:3000";
  const curlSnippet = activeAgent
    ? `curl -X POST "${origin}/api/v1/runtime/agents/${activeAgent.id}/chat" \\
  -H "Authorization: Bearer ath_YOUR_API_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{"message": "你好，请介绍一下你的能力", "stream": false}'`
    : "";
  const openaiSnippet = activeAgent
    ? `from openai import OpenAI

client = OpenAI(
    base_url="${origin}/api/v1/runtime/openai",
    api_key="ath_YOUR_API_KEY",
)

resp = client.chat.completions.create(
    model="${activeAgent.id}",
    messages=[{"role": "user", "content": "你好"}],
)
print(resp.choices[0].message.content)`
    : "";

  return (
    <div className="grid h-[calc(100vh-3rem)] min-h-[680px] gap-4 lg:grid-cols-12">
      {/* LEFT COLUMN: Agent Directory */}
      <div className="panel-surface flex flex-col overflow-hidden rounded-xl lg:col-span-3 xl:col-span-2">
        <div className="space-y-2.5 border-b border-white/[0.07] bg-[#141418] p-3">
          <div className="flex items-center justify-between gap-2">
            <span className="font-mono-tech text-[10px] tracking-[0.16em] text-zinc-400">
              AGENTS ({agents.length})
            </span>
            <button
              type="button"
              onClick={onOpenCreateAgent}
              className="btn-gold rounded-md px-2.5 py-1 text-[11px]"
            >
              + 新建
            </button>
          </div>
          <input
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="搜索名称或模型..."
            className="well-surface w-full rounded-lg px-2.5 py-1.5 text-xs text-white placeholder:text-zinc-600 focus:border-amber-400/50"
          />
          <button
            type="button"
            onClick={onOpenProviders}
            className="well-surface flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-[11px] text-zinc-300 transition hover:border-amber-400/35 hover:text-white"
          >
            <span>模型供应商</span>
            <span className="font-mono-tech rounded bg-white/[0.06] px-1.5 py-0.5 text-[10px] text-amber-300">
              {providers.length}
            </span>
          </button>
        </div>

        <div className="flex-1 space-y-1.5 overflow-y-auto p-2.5">
          {filteredAgents.length === 0 ? (
            <div className="rounded-lg border border-dashed border-white/10 p-4 text-center text-xs text-zinc-500">
              {agents.length === 0 ? "暂无 Agent，点击上方「+ 新建」" : "无匹配 Agent"}
            </div>
          ) : (
            filteredAgents.map((a) => {
              const cfg = normalizeDraftConfig(a.draft_config);
              const selected = activeAgent?.id === a.id;
              return (
                <button
                  key={a.id}
                  type="button"
                  onClick={() => onSelectAgent(a.id)}
                  className={`relative w-full rounded-lg border p-2.5 text-left transition ${
                    selected
                      ? "border-amber-400/45 bg-amber-400/[0.08]"
                      : "border-white/[0.06] bg-[#0c0c0f] hover:border-white/15"
                  }`}
                >
                  {selected && (
                    <span className="absolute top-2 bottom-2 left-0 w-0.5 rounded-r bg-[#e5a93c]" />
                  )}
                  <div className="flex items-center justify-between gap-1.5">
                    <span className="truncate text-xs font-semibold text-white">{a.name}</span>
                    <span
                      title={a.active_release_id ? "已发布 Release" : "仅草稿"}
                      className={`h-2 w-2 shrink-0 rounded-full ${
                        a.active_release_id
                          ? "bg-teal-400 shadow-[0_0_6px_rgba(45,212,191,0.65)]"
                          : "bg-zinc-600"
                      }`}
                    />
                  </div>
                  {a.description && (
                    <div className="mt-0.5 truncate text-[11px] text-zinc-400">
                      {a.description}
                    </div>
                  )}
                  <div className="mt-1.5 flex items-center gap-1.5">
                    <span className="font-mono-tech truncate rounded border border-white/[0.07] bg-black/50 px-1.5 py-0.5 text-[10px] text-zinc-300">
                      {cfg.model_name}
                    </span>
                    {!cfg.model_provider_id && (
                      <span className="font-mono-tech rounded border border-amber-400/30 bg-amber-400/10 px-1 py-0.5 text-[9px] text-amber-300">
                        UNBOUND
                      </span>
                    )}
                  </div>
                </button>
              );
            })
          )}
        </div>
      </div>

      {/* MIDDLE + RIGHT COLUMNS */}
      {!activeAgent ? (
        <div className="panel-surface bg-dot-matrix flex flex-col items-center justify-center rounded-xl p-10 text-center lg:col-span-9 xl:col-span-10">
          <div className="font-mono-tech rounded border border-amber-400/30 bg-amber-400/10 px-2.5 py-1 text-[10px] tracking-[0.18em] text-amber-300">
            AGENT WORKBENCH // EMPTY
          </div>
          <h3 className="font-display mt-4 text-3xl text-white">开始构建你的第一个 ReAct Agent</h3>
          <p className="mt-2 max-w-md text-xs leading-relaxed text-zinc-400">
            先接入模型供应商（OpenAI / DeepSeek / 通义千问 / Ollama 等），再通过场景模板或自定义蓝图创建 Agent，支持动态变量编排、容灾链路与流式调试。
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <button
              type="button"
              onClick={onOpenProviders}
              className="panel-surface rounded-lg px-4 py-2 text-xs font-medium text-zinc-200 transition hover:border-white/20 hover:text-white"
            >
              01. 配置模型供应商 ({providers.length})
            </button>
            <button
              type="button"
              onClick={onOpenCreateAgent}
              className="btn-gold rounded-lg px-5 py-2 text-xs"
            >
              02. 创建新 Agent
            </button>
          </div>
        </div>
      ) : (
        <>
          {/* MIDDLE COLUMN: Agent Config Blueprint */}
          <div className="panel-surface flex flex-col overflow-hidden rounded-xl lg:col-span-5 xl:col-span-6">
            {/* Sticky Header */}
            <div className="space-y-3 border-b border-white/[0.07] bg-[#141418] px-4 py-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center gap-2">
                    <input
                      value={editName}
                      onChange={(e) => setEditName(e.target.value)}
                      className="font-display w-full max-w-xs rounded border border-transparent bg-transparent px-1.5 py-0.5 text-xl text-white outline-none hover:border-white/10 focus:border-amber-400/50 focus:bg-[#060608]"
                      placeholder="Agent 名称"
                    />
                    {isDirty && (
                      <span className="font-mono-tech shrink-0 rounded-full border border-amber-400/35 bg-amber-400/15 px-2 py-0.5 text-[10px] text-amber-300">
                        ● UNSAVED
                      </span>
                    )}
                  </div>
                  <input
                    value={editDesc}
                    onChange={(e) => setEditDesc(e.target.value)}
                    placeholder="添加职责描述..."
                    className="w-full rounded border border-transparent bg-transparent px-1.5 py-0.5 text-xs text-zinc-400 outline-none hover:border-white/10 focus:border-amber-400/50 focus:bg-[#060608] focus:text-zinc-200"
                  />
                </div>

                <div className="flex shrink-0 items-center gap-2">
                  <button
                    type="button"
                    disabled={saving || !isDirty}
                    onClick={() => saveDraft()}
                    className="btn-gold rounded-lg px-3 py-1.5 text-xs"
                    title="快捷键 Cmd/Ctrl + S"
                  >
                    {saving ? "保存中..." : "保存草稿"}
                  </button>
                  <button
                    type="button"
                    onClick={() => setStudioTab("release")}
                    className="rounded-lg border border-teal-400/35 bg-teal-400/10 px-3 py-1.5 text-xs font-medium text-teal-300 transition hover:bg-teal-400/20"
                  >
                    发布版本
                  </button>
                  <button
                    type="button"
                    disabled={deleting}
                    onClick={handleDeleteAgent}
                    className="rounded-lg border border-white/10 px-2.5 py-1.5 text-xs text-rose-400 transition hover:border-rose-500/40 hover:bg-rose-500/10"
                  >
                    删除
                  </button>
                </div>
              </div>

              {notice && (
                <div
                  className={`rounded-lg border px-3 py-1.5 text-xs ${
                    notice.type === "ok"
                      ? "border-teal-400/35 bg-teal-400/10 text-teal-300"
                      : "border-rose-500/40 bg-rose-500/10 text-rose-300"
                  }`}
                >
                  {notice.text}
                </div>
              )}

              {/* Numbered Section Tabs */}
              <div className="flex flex-wrap gap-1.5">
                {(
                  [
                    ["prompt", "01", "人设与提示词"],
                    ["model", "02", "模型与推理"],
                    [
                      "assets",
                      "03",
                      `能力挂载 (${
                        draft.skill_ids.length +
                        draft.knowledge_base_ids.length +
                        draft.mcp_server_ids.length
                      })`,
                    ],
                    ["release", "04", `版本发布 (${releases.length})`],
                  ] as const
                ).map(([key, idx, label]) => {
                  const active = studioTab === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      onClick={() => setStudioTab(key)}
                      className={`flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                        active
                          ? "border-amber-400/45 bg-amber-400/12 text-amber-200"
                          : "border-transparent text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-200"
                      }`}
                    >
                      <span
                        className={`font-mono-tech text-[10px] ${
                          active ? "text-[#e5a93c]" : "text-zinc-600"
                        }`}
                      >
                        {idx}
                      </span>
                      <span>{label}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Tab Body */}
            <div className="flex-1 space-y-5 overflow-y-auto p-4">
              {studioTab === "prompt" && (
                <>
                  {/* System Prompt IDE Pod */}
                  <div className="space-y-3 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono-tech text-[11px] tracking-wider text-zinc-300 uppercase">
                        01 // SYSTEM PROMPT
                      </span>
                      <div className="font-mono-tech flex items-center gap-2.5 text-[11px] text-zinc-400">
                        <span>
                          {draft.system_prompt.length} CHARS · ~
                          {estimatePromptTokens(draft.system_prompt)} TOKENS
                        </span>
                        <button
                          type="button"
                          onClick={() => setPromptExpanded((v) => !v)}
                          className="rounded border border-white/10 bg-white/[0.03] px-2 py-0.5 text-[10px] text-zinc-300 hover:border-white/20"
                        >
                          {promptExpanded ? "标准高度" : "专注放大"}
                        </button>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5">
                      {PROMPT_SNIPPETS.map((snippet) => (
                        <button
                          key={snippet.id}
                          type="button"
                          onClick={() => appendSnippet(snippet.content)}
                          title={snippet.description}
                          className="rounded-md border border-white/10 bg-[#141418] px-2 py-1 text-[11px] text-zinc-300 transition hover:border-amber-400/45 hover:text-amber-200"
                        >
                          + {snippet.label}
                        </button>
                      ))}
                    </div>

                    <textarea
                      value={draft.system_prompt}
                      onChange={(e) => updateDraft({ system_prompt: e.target.value })}
                      rows={promptExpanded ? 16 : 9}
                      placeholder="输入 System Prompt，支持 {{variable}} 动态占位符..."
                      className="well-surface font-mono-tech w-full rounded-lg p-3 text-xs leading-relaxed text-zinc-100 placeholder:text-zinc-600 focus:border-amber-400/50"
                    />

                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        value={newVarNameInput}
                        onChange={(e) => setNewVarNameInput(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") {
                            e.preventDefault();
                            insertPromptVariable();
                          }
                        }}
                        placeholder="输入新变量名，如 user_name"
                        className="well-surface font-mono-tech w-52 rounded-md px-2.5 py-1 text-xs text-white placeholder:text-zinc-600"
                      />
                      <button
                        type="button"
                        onClick={insertPromptVariable}
                        className="rounded-md border border-white/10 bg-white/[0.05] px-2.5 py-1 text-xs text-zinc-200 hover:border-amber-400/40 hover:text-amber-200"
                      >
                        插入 {"{{变量}}"}
                      </button>
                    </div>
                  </div>

                  {/* Variables Schema Matrix */}
                  <div className="space-y-2.5 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono-tech text-[11px] tracking-wider text-zinc-300 uppercase">
                        VARIABLES SCHEMA ({detectedVariables.length})
                      </span>
                      <span className="text-[11px] text-zinc-500">
                        自动同步 {"{{var}}"}，默认值将在运行时自动注入
                      </span>
                    </div>
                    {detectedVariables.length === 0 ? (
                      <p className="text-xs text-zinc-500">
                        Prompt 中暂未检测到 {"{{变量}}"}。可在上方使用如 {"{{company_name}}"} 的语法定义动态参数。
                      </p>
                    ) : (
                      <div className="space-y-2">
                        {detectedVariables.map((varName) => {
                          const spec = draft.variables_schema[varName] ?? {
                            description: "",
                            default_value: "",
                            required: false,
                          };
                          return (
                            <div
                              key={varName}
                              className="grid items-center gap-2 rounded-lg border border-white/[0.07] bg-[#131317] p-2.5 sm:grid-cols-12"
                            >
                              <div className="font-mono-tech text-xs text-amber-300 sm:col-span-3">
                                {`{{${varName}}}`}
                              </div>
                              <input
                                value={spec.default_value}
                                onChange={(e) =>
                                  updateVariableSpec(varName, { default_value: e.target.value })
                                }
                                placeholder="默认值"
                                className="well-surface rounded px-2 py-1 text-xs text-white sm:col-span-4"
                              />
                              <input
                                value={spec.description}
                                onChange={(e) =>
                                  updateVariableSpec(varName, { description: e.target.value })
                                }
                                placeholder="变量说明"
                                className="well-surface rounded px-2 py-1 text-xs text-white sm:col-span-3"
                              />
                              <label className="flex items-center justify-end gap-1.5 text-[11px] text-zinc-300 sm:col-span-2">
                                <input
                                  type="checkbox"
                                  checked={spec.required}
                                  onChange={(e) =>
                                    updateVariableSpec(varName, { required: e.target.checked })
                                  }
                                  className="accent-[#e5a93c]"
                                />
                                必填
                              </label>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  {/* Opening & Suggested Questions */}
                  <div className="space-y-3 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-4">
                    <span className="font-mono-tech text-[11px] tracking-wider text-zinc-300 uppercase">
                      CONVERSATION STARTERS
                    </span>
                    <div>
                      <label className="mb-1 block text-xs text-zinc-400">对话开场白</label>
                      <textarea
                        value={draft.opening_message}
                        onChange={(e) => updateDraft({ opening_message: e.target.value })}
                        rows={2}
                        placeholder="新会话开始时向用户展示的欢迎语..."
                        className="well-surface w-full rounded-lg p-2.5 text-xs text-white placeholder:text-zinc-600"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-xs text-zinc-400">
                        预设引导提问（Playground 一键发送）
                      </label>
                      <div className="mb-2 space-y-1.5">
                        {draft.suggested_questions.map((q, idx) => (
                          <div
                            key={`${q}-${idx}`}
                            className="flex items-center justify-between gap-2 rounded-lg border border-white/[0.07] bg-[#131317] px-2.5 py-1.5 text-xs text-zinc-200"
                          >
                            <span className="truncate">{q}</span>
                            <button
                              type="button"
                              onClick={() =>
                                updateDraft({
                                  suggested_questions: draft.suggested_questions.filter(
                                    (_, i) => i !== idx,
                                  ),
                                })
                              }
                              className="text-rose-400 hover:text-rose-300"
                            >
                              移除
                            </button>
                          </div>
                        ))}
                      </div>
                      <div className="flex gap-2">
                        <input
                          value={newQuestionInput}
                          onChange={(e) => setNewQuestionInput(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") {
                              e.preventDefault();
                              addSuggestedQuestion();
                            }
                          }}
                          placeholder="添加预设问题后回车..."
                          className="well-surface flex-1 rounded-lg px-2.5 py-1.5 text-xs text-white placeholder:text-zinc-600"
                        />
                        <button
                          type="button"
                          onClick={addSuggestedQuestion}
                          className="rounded-lg border border-white/10 bg-white/[0.05] px-3 py-1.5 text-xs text-zinc-200 hover:border-amber-400/40"
                        >
                          添加
                        </button>
                      </div>
                    </div>
                  </div>

                  {/* Prompt Version History */}
                  <div className="space-y-3 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-4">
                    <span className="font-mono-tech text-[11px] tracking-wider text-zinc-300 uppercase">
                      PROMPT HISTORY ({promptVersions.length})
                    </span>
                    <div className="flex gap-2">
                      <input
                        value={commitMessage}
                        onChange={(e) => setCommitMessage(e.target.value)}
                        placeholder="提交说明，例如：增加知识库引用约束"
                        className="well-surface flex-1 rounded-lg px-2.5 py-1.5 text-xs text-white placeholder:text-zinc-600"
                      />
                      <button
                        type="button"
                        disabled={savingPromptVer}
                        onClick={handleSavePromptVersion}
                        className="rounded-lg border border-amber-400/35 bg-amber-400/12 px-3 py-1.5 text-xs font-medium text-amber-200 hover:bg-amber-400/20 disabled:opacity-50"
                      >
                        {savingPromptVer ? "提交中..." : "存为新版本"}
                      </button>
                    </div>
                    <div className="max-h-56 space-y-1.5 overflow-y-auto">
                      {promptVersions.map((pv) => {
                        const isPreview = previewPromptId === pv.id;
                        return (
                          <div
                            key={pv.id}
                            className="rounded-lg border border-white/[0.07] bg-[#131317] p-2.5 text-xs"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <div className="min-w-0">
                                <span className="font-mono-tech mr-2 rounded border border-amber-400/30 bg-amber-400/10 px-1.5 py-0.5 text-[10px] text-amber-300">
                                  v{pv.version_num}
                                </span>
                                <span className="text-zinc-200">
                                  {pv.commit_message || "未填写提交说明"}
                                </span>
                              </div>
                              <div className="flex shrink-0 items-center gap-2.5">
                                <button
                                  type="button"
                                  onClick={() => setPreviewPromptId(isPreview ? null : pv.id)}
                                  className="text-[11px] text-zinc-400 hover:text-white"
                                >
                                  {isPreview ? "收起" : "预览"}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => {
                                    updateDraft({
                                      system_prompt: pv.system_prompt,
                                      variables_schema: {
                                        ...draft.variables_schema,
                                        ...(pv.variables_schema || {}),
                                      },
                                    });
                                    setNotice({
                                      type: "ok",
                                      text: `已将 Prompt v${pv.version_num} 恢复至当前草稿`,
                                    });
                                  }}
                                  className="text-[11px] text-amber-300 hover:text-amber-200"
                                >
                                  恢复到此版本
                                </button>
                              </div>
                            </div>
                            {isPreview && (
                              <pre className="well-surface font-mono-tech mt-2 max-h-32 overflow-y-auto whitespace-pre-wrap rounded p-2 text-[11px] text-zinc-300">
                                {pv.system_prompt}
                              </pre>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                </>
              )}

              {studioTab === "model" && (
                <>
                  {/* Primary Model */}
                  <div className="space-y-3 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-4">
                    <div className="flex items-center justify-between">
                      <span className="font-mono-tech text-[11px] tracking-wider text-zinc-300 uppercase">
                        01 // PRIMARY MODEL
                      </span>
                      <button
                        type="button"
                        onClick={onOpenProviders}
                        className="text-xs text-amber-300 hover:text-amber-200"
                      >
                        管理模型供应商 →
                      </button>
                    </div>

                    <div className="grid gap-3 sm:grid-cols-2">
                      <div>
                        <label className="mb-1 block text-xs text-zinc-400">模型供应商</label>
                        <select
                          value={draft.model_provider_id || ""}
                          onChange={(e) => {
                            const nextPid = e.target.value || null;
                            const found = providers.find((p) => p.id === nextPid);
                            updateDraft({
                              model_provider_id: nextPid,
                              ...(found && found.default_models.length > 0
                                ? { model_name: found.default_models[0] }
                                : {}),
                            });
                          }}
                          className="well-surface w-full rounded-lg px-3 py-2 text-xs text-white"
                        >
                          <option value="">暂不绑定供应商</option>
                          {providers.map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.name} ({p.masked_api_key})
                            </option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <label className="mb-1 block text-xs text-zinc-400">
                          模型 ID（可点选推荐或自由输入）
                        </label>
                        <input
                          value={draft.model_name}
                          onChange={(e) => updateDraft({ model_name: e.target.value })}
                          placeholder="gpt-4o-mini"
                          className="well-surface font-mono-tech w-full rounded-lg px-3 py-2 text-xs text-white"
                        />
                      </div>
                    </div>

                    {primaryProvider && primaryProvider.default_models.length > 0 && (
                      <div className="flex flex-wrap gap-1.5">
                        {primaryProvider.default_models.map((m) => (
                          <button
                            key={m}
                            type="button"
                            onClick={() => updateDraft({ model_name: m })}
                            className={`font-mono-tech rounded-md border px-2 py-0.5 text-[11px] transition ${
                              draft.model_name === m
                                ? "border-amber-400/50 bg-amber-400/15 text-amber-200"
                                : "border-white/10 bg-[#141418] text-zinc-400 hover:text-white"
                            }`}
                          >
                            {m}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Failover Fallback Chain */}
                  <div className="space-y-3 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-4">
                    <div className="flex items-center justify-between gap-2">
                      <div>
                        <span className="font-mono-tech text-[11px] tracking-wider text-zinc-300 uppercase">
                          02 // FAILOVER CHAIN ({draft.fallback_models.length})
                        </span>
                        <p className="mt-0.5 text-[11px] text-zinc-500">
                          主模型异常或超时时，按序号自动降级切换备用模型
                        </p>
                      </div>
                      <button
                        type="button"
                        disabled={providers.length === 0}
                        onClick={addFallbackRow}
                        className="rounded-lg border border-white/10 bg-white/[0.05] px-2.5 py-1 text-xs text-zinc-200 hover:border-amber-400/40 disabled:opacity-40"
                      >
                        + 添加备用模型
                      </button>
                    </div>

                    {draft.fallback_models.length === 0 ? (
                      <p className="text-xs text-zinc-500">未配置容灾备用模型。</p>
                    ) : (
                      <div className="space-y-2 border-l border-amber-400/30 pl-3">
                        {draft.fallback_models.map((fb, idx) => {
                          const fbProvider = providers.find((p) => p.id === fb.model_provider_id);
                          return (
                            <div
                              key={idx}
                              className="flex flex-wrap items-center gap-2 rounded-lg border border-white/[0.07] bg-[#131317] p-2.5"
                            >
                              <span className="font-mono-tech rounded border border-amber-400/30 bg-amber-400/10 px-1.5 py-0.5 text-[10px] text-amber-300">
                                FB#{idx + 1}
                              </span>
                              <select
                                value={fb.model_provider_id}
                                onChange={(e) => {
                                  const nextPid = e.target.value;
                                  const nextP = providers.find((p) => p.id === nextPid);
                                  updateFallbackRow(idx, {
                                    model_provider_id: nextPid,
                                    model_name:
                                      nextP?.default_models[0] || fb.model_name || "gpt-4o-mini",
                                  });
                                }}
                                className="well-surface min-w-[140px] flex-1 rounded px-2 py-1 text-xs text-white"
                              >
                                <option value="">选择供应商</option>
                                {providers.map((p) => (
                                  <option key={p.id} value={p.id}>
                                    {p.name}
                                  </option>
                                ))}
                              </select>
                              <input
                                value={fb.model_name}
                                onChange={(e) =>
                                  updateFallbackRow(idx, { model_name: e.target.value })
                                }
                                list={`fb-models-${idx}`}
                                placeholder="备用模型 ID"
                                className="well-surface font-mono-tech min-w-[150px] flex-1 rounded px-2 py-1 text-xs text-white"
                              />
                              {fbProvider && fbProvider.default_models.length > 0 && (
                                <datalist id={`fb-models-${idx}`}>
                                  {fbProvider.default_models.map((m) => (
                                    <option key={m} value={m} />
                                  ))}
                                </datalist>
                              )}
                              <div className="flex items-center gap-1">
                                <button
                                  type="button"
                                  disabled={idx === 0}
                                  onClick={() => moveFallbackRow(idx, -1)}
                                  className="rounded border border-white/10 px-1.5 py-0.5 text-[11px] text-zinc-300 disabled:opacity-30"
                                >
                                  ↑
                                </button>
                                <button
                                  type="button"
                                  disabled={idx === draft.fallback_models.length - 1}
                                  onClick={() => moveFallbackRow(idx, 1)}
                                  className="rounded border border-white/10 px-1.5 py-0.5 text-[11px] text-zinc-300 disabled:opacity-30"
                                >
                                  ↓
                                </button>
                                <button
                                  type="button"
                                  onClick={() =>
                                    updateDraft({
                                      fallback_models: draft.fallback_models.filter(
                                        (_, i) => i !== idx,
                                      ),
                                    })
                                  }
                                  className="rounded px-1.5 py-0.5 text-[11px] text-rose-400 hover:bg-rose-500/10"
                                >
                                  删除
                                </button>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  {/* Inference Hyperparameters */}
                  <div className="space-y-4 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono-tech text-[11px] tracking-wider text-zinc-300 uppercase">
                        03 // INFERENCE PARAMETERS
                      </span>
                      <div className="flex gap-1.5">
                        {[
                          { label: "严谨", t: 0.2, p: 0.85 },
                          { label: "平衡", t: 0.7, p: 1.0 },
                          { label: "创意", t: 1.1, p: 0.95 },
                        ].map((preset) => (
                          <button
                            key={preset.label}
                            type="button"
                            onClick={() =>
                              updateDraft({ temperature: preset.t, top_p: preset.p })
                            }
                            className="rounded border border-white/10 bg-[#141418] px-2.5 py-0.5 text-[11px] text-zinc-300 hover:border-amber-400/50 hover:text-amber-200"
                          >
                            {preset.label}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="grid gap-4 sm:grid-cols-2">
                      <div>
                        <div className="mb-2 flex justify-between text-xs text-zinc-300">
                          <span>Temperature</span>
                          <span className="font-mono-tech text-amber-300">
                            {draft.temperature.toFixed(2)}
                          </span>
                        </div>
                        <input
                          type="range"
                          min={0}
                          max={2}
                          step={0.05}
                          value={draft.temperature}
                          onChange={(e) =>
                            updateDraft({ temperature: Number(e.target.value) })
                          }
                          className="athena-range w-full"
                        />
                      </div>

                      <div>
                        <div className="mb-2 flex justify-between text-xs text-zinc-300">
                          <span>Top P</span>
                          <span className="font-mono-tech text-amber-300">
                            {draft.top_p.toFixed(2)}
                          </span>
                        </div>
                        <input
                          type="range"
                          min={0}
                          max={1}
                          step={0.05}
                          value={draft.top_p}
                          onChange={(e) => updateDraft({ top_p: Number(e.target.value) })}
                          className="athena-range w-full"
                        />
                      </div>
                    </div>

                    <div>
                      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-xs text-zinc-300">
                        <span>Max Tokens（单步最大输出）</span>
                        <div className="flex flex-wrap gap-1">
                          {MAX_TOKEN_PRESETS.map((val) => (
                            <button
                              key={val}
                              type="button"
                              onClick={() => updateDraft({ max_tokens: val })}
                              className={`font-mono-tech rounded border px-1.5 py-0.5 text-[10px] ${
                                draft.max_tokens === val
                                  ? "border-amber-400/50 bg-amber-400/15 text-amber-200"
                                  : "border-white/10 bg-[#141418] text-zinc-400"
                              }`}
                            >
                              {val >= 1024 ? `${val / 1024}K` : val}
                            </button>
                          ))}
                        </div>
                      </div>
                      <input
                        type="number"
                        min={1}
                        max={128000}
                        value={draft.max_tokens}
                        onChange={(e) =>
                          updateDraft({
                            max_tokens: Math.min(128000, Math.max(1, Number(e.target.value) || 1)),
                          })
                        }
                        className="well-surface font-mono-tech w-full rounded-lg px-3 py-1.5 text-xs text-white"
                      />
                    </div>

                    <div className="grid gap-3 sm:grid-cols-2">
                      <div>
                        <div className="mb-2 flex justify-between text-xs text-zinc-300">
                          <span>ReAct Max Steps</span>
                          <span className="font-mono-tech text-amber-300">{draft.max_steps}</span>
                        </div>
                        <input
                          type="range"
                          min={1}
                          max={50}
                          step={1}
                          value={draft.max_steps}
                          onChange={(e) => updateDraft({ max_steps: Number(e.target.value) })}
                          className="athena-range w-full"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs text-zinc-300">执行引擎</label>
                        <select
                          value={draft.engine_name}
                          onChange={(e) => updateDraft({ engine_name: e.target.value })}
                          className="well-surface w-full rounded-lg px-3 py-1.5 text-xs text-white"
                        >
                          <option value="native_react">native_react（Athena 原生异步 ReAct）</option>
                        </select>
                      </div>
                    </div>
                  </div>
                </>
              )}

              {studioTab === "assets" && (
                <div className="space-y-4">
                  {/* Skills */}
                  <div className="space-y-2.5 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-4">
                    <div className="flex items-center justify-between">
                      <div>
                        <h4 className="font-mono-tech text-[11px] tracking-wider text-teal-300 uppercase">
                          SKILLS // 渐进式加载 (load_skill)
                        </h4>
                        <p className="mt-0.5 text-[11px] text-zinc-500">
                          仅注入技能目录，模型按需拉取完整 Markdown 指令
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={onJumpToAssetsTab}
                        className="text-xs text-amber-300 hover:text-amber-200"
                      >
                        前往资产中心新建 →
                      </button>
                    </div>
                    {skills.length === 0 ? (
                      <p className="text-xs text-zinc-500">暂无可用 Skill。</p>
                    ) : (
                      <div className="grid gap-2 sm:grid-cols-2">
                        {skills.map((skill) => {
                          const mounted = draft.skill_ids.includes(skill.id);
                          return (
                            <label
                              key={skill.id}
                              className={`flex cursor-pointer items-start gap-2.5 rounded-lg border p-2.5 transition ${
                                mounted
                                  ? "border-teal-400/45 bg-teal-400/[0.08]"
                                  : "border-white/[0.07] bg-[#131317] hover:border-white/15"
                              }`}
                            >
                              <input
                                type="checkbox"
                                checked={mounted}
                                onChange={() => toggleAssetId("skill_ids", skill.id)}
                                className="mt-0.5 accent-teal-400"
                              />
                              <div className="min-w-0">
                                <div className="truncate text-xs font-medium text-white">
                                  {skill.name}
                                </div>
                                <div className="font-mono-tech text-[10px] text-teal-300">
                                  {skill.slug} · v{skill.version}
                                </div>
                                <div className="mt-0.5 line-clamp-2 text-[11px] text-zinc-400">
                                  {skill.description}
                                </div>
                              </div>
                            </label>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  {/* Knowledge Bases */}
                  <div className="space-y-2.5 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-4">
                    <div>
                      <h4 className="font-mono-tech text-[11px] tracking-wider text-sky-300 uppercase">
                        KNOWLEDGE RAG // 混合检索 (search_knowledge)
                      </h4>
                      <p className="mt-0.5 text-[11px] text-zinc-500">
                        挂载后自动为模型暴露 `search_knowledge` 工具
                      </p>
                    </div>
                    {knowledgeBases.length === 0 ? (
                      <p className="text-xs text-zinc-500">暂无可用知识库。</p>
                    ) : (
                      <div className="grid gap-2 sm:grid-cols-2">
                        {knowledgeBases.map((kb) => {
                          const mounted = draft.knowledge_base_ids.includes(kb.id);
                          return (
                            <label
                              key={kb.id}
                              className={`flex cursor-pointer items-start gap-2.5 rounded-lg border p-2.5 transition ${
                                mounted
                                  ? "border-sky-400/45 bg-sky-400/[0.08]"
                                  : "border-white/[0.07] bg-[#131317] hover:border-white/15"
                              }`}
                            >
                              <input
                                type="checkbox"
                                checked={mounted}
                                onChange={() => toggleAssetId("knowledge_base_ids", kb.id)}
                                className="mt-0.5 accent-sky-400"
                              />
                              <div className="min-w-0">
                                <div className="truncate text-xs font-medium text-white">
                                  {kb.name}
                                </div>
                                <div className="font-mono-tech text-[10px] text-sky-300">
                                  chunk={kb.chunk_size} · overlap={kb.chunk_overlap}
                                </div>
                                {kb.description && (
                                  <div className="mt-0.5 line-clamp-2 text-[11px] text-zinc-400">
                                    {kb.description}
                                  </div>
                                )}
                              </div>
                            </label>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  {/* Remote MCP Servers */}
                  <div className="space-y-2.5 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-4">
                    <div>
                      <h4 className="font-mono-tech text-[11px] tracking-wider text-amber-300 uppercase">
                        REMOTE MCP // 外部工具网关
                      </h4>
                      <p className="mt-0.5 text-[11px] text-zinc-500">
                        自动将同步缓存的远程工具注入模型 Function Calling
                      </p>
                    </div>
                    {mcpServers.length === 0 ? (
                      <p className="text-xs text-zinc-500">暂无已注册 MCP Server。</p>
                    ) : (
                      <div className="space-y-2">
                        {mcpServers.map((mcp) => {
                          const mounted = draft.mcp_server_ids.includes(mcp.id);
                          return (
                            <div
                              key={mcp.id}
                              className={`rounded-lg border p-3 transition ${
                                mounted
                                  ? "border-amber-400/45 bg-amber-400/[0.08]"
                                  : "border-white/[0.07] bg-[#131317]"
                              }`}
                            >
                              <div className="flex items-center justify-between gap-2">
                                <label className="flex cursor-pointer items-center gap-2">
                                  <input
                                    type="checkbox"
                                    checked={mounted}
                                    onChange={() => toggleAssetId("mcp_server_ids", mcp.id)}
                                    className="accent-[#e5a93c]"
                                  />
                                  <div>
                                    <div className="text-xs font-medium text-white">
                                      {mcp.name}
                                    </div>
                                    <div className="font-mono-tech text-[10px] text-zinc-400">
                                      {mcp.endpoint_url}
                                    </div>
                                  </div>
                                </label>
                                <button
                                  type="button"
                                  disabled={syncingMcpId === mcp.id}
                                  onClick={() => handleSyncMcp(mcp.id)}
                                  className="rounded border border-white/10 bg-white/[0.04] px-2 py-1 text-[11px] text-zinc-300 hover:border-amber-400/40 disabled:opacity-50"
                                >
                                  {syncingMcpId === mcp.id ? "同步中..." : "Sync 工具"}
                                </button>
                              </div>
                              {mcp.cached_tools.length > 0 && (
                                <div className="mt-2 flex flex-wrap gap-1">
                                  {mcp.cached_tools.map((t) => (
                                    <span
                                      key={t.name}
                                      className="font-mono-tech rounded border border-white/10 bg-black/50 px-1.5 py-0.5 text-[10px] text-amber-200"
                                    >
                                      {t.name}
                                    </span>
                                  ))}
                                </div>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </div>
              )}

              {studioTab === "release" && (
                <div className="space-y-4">
                  {/* Publish Form */}
                  <div className="space-y-3 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-4">
                    <h4 className="font-mono-tech text-[11px] tracking-wider text-teal-300 uppercase">
                      PUBLISH IMMUTABLE RELEASE
                    </h4>
                    <p className="text-[11px] text-zinc-400">
                      发布时会冻结当前草稿的模型、超参数、资产挂载与指定 Prompt，线上生产 API 仅读取活跃 Release。
                    </p>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <div>
                        <label className="mb-1 block text-xs text-zinc-400">版本号</label>
                        <input
                          value={releaseVersionInput}
                          onChange={(e) => setReleaseVersionInput(e.target.value)}
                          placeholder="v1.0.0"
                          className="well-surface font-mono-tech w-full rounded-lg px-3 py-1.5 text-xs text-white"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs text-zinc-400">
                          绑定 Prompt 版本（可选）
                        </label>
                        <select
                          value={selectedPromptVerId}
                          onChange={(e) => setSelectedPromptVerId(e.target.value)}
                          className="well-surface w-full rounded-lg px-3 py-1.5 text-xs text-white"
                        >
                          <option value="">使用当前草稿 System Prompt</option>
                          {promptVersions.map((pv) => (
                            <option key={pv.id} value={pv.id}>
                              v{pv.version_num} - {pv.commit_message || "无备注"}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>
                    <button
                      type="button"
                      disabled={publishing}
                      onClick={handlePublishRelease}
                      className="rounded-lg border border-teal-400/40 bg-teal-400/15 px-4 py-2 text-xs font-semibold text-teal-200 transition hover:bg-teal-400/25 disabled:opacity-50"
                    >
                      {publishing ? "发布中..." : "立即发布版本"}
                    </button>
                  </div>

                  {/* Release History */}
                  <div className="space-y-2 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-4">
                    <h4 className="font-mono-tech text-[11px] tracking-wider text-zinc-300 uppercase">
                      RELEASE HISTORY ({releases.length})
                    </h4>
                    {releases.length === 0 ? (
                      <p className="text-xs text-zinc-500">尚未发布过生产版本。</p>
                    ) : (
                      <div className="space-y-2">
                        {releases.map((rel) => (
                          <div
                            key={rel.id}
                            className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-white/[0.07] bg-[#131317] p-2.5 text-xs"
                          >
                            <div>
                              <span className="font-mono-tech font-semibold text-white">
                                {rel.release_version}
                              </span>
                              {rel.is_active && (
                                <span className="font-mono-tech ml-2 rounded-full border border-teal-400/35 bg-teal-400/15 px-2 py-0.5 text-[10px] text-teal-300">
                                  ACTIVE
                                </span>
                              )}
                              <div className="font-mono-tech mt-0.5 text-[10px] text-zinc-400">
                                model={String(rel.snapshot?.model_name || "")} · id=
                                {rel.id.slice(0, 8)}
                              </div>
                            </div>
                            <span className="font-mono-tech text-[11px] text-zinc-500">
                              {new Date(rel.published_at).toLocaleString()}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* API Integration & API Keys */}
                  <div className="space-y-3 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-4">
                    <h4 className="font-mono-tech text-[11px] tracking-wider text-zinc-300 uppercase">
                      API / OPENAI SDK INTEGRATION
                    </h4>

                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between text-[11px] text-zinc-400">
                        <span>cURL 调用示例</span>
                        <button
                          type="button"
                          onClick={() => copySnippet("curl", curlSnippet)}
                          className="text-amber-300 hover:text-amber-200"
                        >
                          {copiedLabel === "curl" ? "已复制" : "复制"}
                        </button>
                      </div>
                      <pre className="well-surface font-mono-tech overflow-x-auto rounded-lg p-2.5 text-[11px] text-zinc-300">
                        {curlSnippet}
                      </pre>
                    </div>

                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between text-[11px] text-zinc-400">
                        <span>OpenAI Python SDK 兼容调用</span>
                        <button
                          type="button"
                          onClick={() => copySnippet("sdk", openaiSnippet)}
                          className="text-amber-300 hover:text-amber-200"
                        >
                          {copiedLabel === "sdk" ? "已复制" : "复制"}
                        </button>
                      </div>
                      <pre className="well-surface font-mono-tech overflow-x-auto rounded-lg p-2.5 text-[11px] text-zinc-300">
                        {openaiSnippet}
                      </pre>
                    </div>

                    <div className="space-y-2 border-t border-white/[0.07] pt-3">
                      <div className="text-xs font-medium text-zinc-300">
                        业务 API Key ({apiKeys.length})
                      </div>
                      <div className="flex gap-2">
                        <input
                          value={newKeyName}
                          onChange={(e) => setNewKeyName(e.target.value)}
                          placeholder="密钥名称"
                          className="well-surface flex-1 rounded-lg px-2.5 py-1.5 text-xs text-white"
                        />
                        <button
                          type="button"
                          onClick={handleCreateApiKey}
                          className="rounded-lg border border-amber-400/35 bg-amber-400/12 px-3 py-1.5 text-xs text-amber-200 hover:bg-amber-400/20"
                        >
                          生成 API Key
                        </button>
                      </div>
                      {createdKeySecret && (
                        <div className="rounded-lg border border-teal-400/35 bg-teal-400/10 p-2.5 text-xs text-teal-200">
                          <div className="font-semibold">
                            请立即保存新生成的明文 API Key（仅展示一次）：
                          </div>
                          <div className="font-mono-tech mt-1 flex items-center justify-between gap-2 text-[11px]">
                            <span className="break-all">{createdKeySecret.plaintext_key}</span>
                            <button
                              type="button"
                              onClick={() =>
                                copySnippet("apikey", createdKeySecret.plaintext_key)
                              }
                              className="btn-gold shrink-0 rounded px-2 py-0.5 text-[11px]"
                            >
                              {copiedLabel === "apikey" ? "已复制" : "复制"}
                            </button>
                          </div>
                        </div>
                      )}
                      {apiKeys.length > 0 && (
                        <div className="space-y-1">
                          {apiKeys.map((k) => (
                            <div
                              key={k.id}
                              className="flex items-center justify-between rounded border border-white/[0.07] bg-[#131317] px-2.5 py-1.5 text-[11px]"
                            >
                              <span className="text-zinc-200">
                                {k.name}{" "}
                                <span className="font-mono-tech text-zinc-500">
                                  ({k.key_prefix}...)
                                </span>
                              </span>
                              <button
                                type="button"
                                onClick={async () => {
                                  await athenaApi.revokeApiKey(token, k.id);
                                  setApiKeys(await athenaApi.listApiKeys(token));
                                }}
                                className="text-rose-400 hover:text-rose-300"
                              >
                                吊销
                              </button>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* RIGHT COLUMN: Multi-turn Playground */}
          <div className="lg:col-span-4 xl:col-span-4">
            <AgentPlayground
              token={token}
              agent={activeAgent}
              draft={draft}
              isDirty={isDirty}
              onAutoSave={saveDraft}
              onAfterRun={onRefreshWorkspace}
              onJumpToModelTab={() => setStudioTab("model")}
            />
          </div>
        </>
      )}
    </div>
  );
}
