"use client";

import { useEffect, useMemo, useState } from "react";
import {
  athenaApi,
  type AgentItem,
  type KnowledgeBaseItem,
  type MCPServerItem,
  type ModelProviderItem,
  type PromptVariableSpec,
  type SkillItem,
} from "@/lib/api";
import {
  AGENT_TEMPLATES,
  estimatePromptTokens,
  extractPromptVariables,
} from "@/lib/agent-presets";

interface CreateAgentModalProps {
  open: boolean;
  token: string;
  providers: ModelProviderItem[];
  skills: SkillItem[];
  knowledgeBases: KnowledgeBaseItem[];
  mcpServers: MCPServerItem[];
  onClose: () => void;
  onOpenProviders: () => void;
  onCreated: (agent: AgentItem) => Promise<void> | void;
}

const TEMP_PRESETS = [
  { label: "精确严谨", value: 0.2, desc: "适合事实问答与结构化提取" },
  { label: "平衡自然", value: 0.7, desc: "适合日常对话与综合推理" },
  { label: "创意发散", value: 1.1, desc: "适合文案创作与头脑风暴" },
];

export function CreateAgentModal({
  open,
  token,
  providers,
  skills,
  knowledgeBases,
  mcpServers,
  onClose,
  onOpenProviders,
  onCreated,
}: CreateAgentModalProps) {
  const [templateId, setTemplateId] = useState<string>(AGENT_TEMPLATES[0].id);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [providerId, setProviderId] = useState<string>("");
  const [modelName, setModelName] = useState("gpt-4o-mini");
  const [temperature, setTemperature] = useState<number>(0.7);
  const [maxTokens, setMaxTokens] = useState<number>(2048);
  const [maxSteps, setMaxSteps] = useState<number>(8);
  const [systemPrompt, setSystemPrompt] = useState(AGENT_TEMPLATES[0].system_prompt);
  const [openingMessage, setOpeningMessage] = useState(AGENT_TEMPLATES[0].opening_message);
  const [suggestedQuestions, setSuggestedQuestions] = useState<string[]>(
    AGENT_TEMPLATES[0].suggested_questions,
  );
  const [variablesSchema, setVariablesSchema] = useState<Record<string, PromptVariableSpec>>(
    AGENT_TEMPLATES[0].variables_schema,
  );
  const [selectedSkillIds, setSelectedSkillIds] = useState<string[]>([]);
  const [selectedKbIds, setSelectedKbIds] = useState<string[]>([]);
  const [selectedMcpIds, setSelectedMcpIds] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    if (!providerId && providers.length > 0) {
      const first = providers[0];
      setProviderId(first.id);
      if (first.default_models.length > 0) {
        setModelName(first.default_models[0]);
      }
    }
  }, [open, providers, providerId]);

  const detectedVariables = useMemo(() => extractPromptVariables(systemPrompt), [systemPrompt]);
  const selectedProvider = providers.find((p) => p.id === providerId) || null;

  if (!open) return null;

  function applyTemplate(tid: string) {
    const tpl = AGENT_TEMPLATES.find((t) => t.id === tid);
    if (!tpl) return;
    setTemplateId(tpl.id);
    if (!name.trim() || AGENT_TEMPLATES.some((t) => t.name === name.trim())) {
      setName(tpl.name);
    }
    setDescription(tpl.description);
    setTemperature(tpl.temperature);
    setMaxTokens(tpl.max_tokens);
    setMaxSteps(tpl.max_steps);
    setSystemPrompt(tpl.system_prompt);
    setOpeningMessage(tpl.opening_message);
    setSuggestedQuestions([...tpl.suggested_questions]);
    setVariablesSchema({ ...tpl.variables_schema });
  }

  function handleProviderChange(newPid: string) {
    setProviderId(newPid);
    const p = providers.find((item) => item.id === newPid);
    if (p && p.default_models.length > 0) {
      setModelName(p.default_models[0]);
    }
  }

  function toggleId(list: string[], setter: (next: string[]) => void, id: string) {
    setter(list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!name.trim()) {
      setError("请填写 Agent 名称");
      return;
    }

    const syncedSchema: Record<string, PromptVariableSpec> = {};
    for (const v of detectedVariables) {
      syncedSchema[v] = variablesSchema[v] ?? {
        description: "",
        default_value: "",
        required: false,
      };
    }

    setSubmitting(true);
    try {
      const created = await athenaApi.createAgent(token, {
        name: name.trim(),
        description: description.trim(),
        draft_config: {
          model_provider_id: providerId ? providerId : null,
          model_name: modelName.trim() || "gpt-4o-mini",
          temperature,
          top_p: 1.0,
          max_tokens: maxTokens,
          max_steps: maxSteps,
          engine_name: "native_react",
          system_prompt: systemPrompt.trim() || "You are a helpful AI assistant.",
          opening_message: openingMessage.trim(),
          suggested_questions: suggestedQuestions,
          variables_schema: syncedSchema,
          skill_ids: selectedSkillIds,
          knowledge_base_ids: selectedKbIds,
          mcp_server_ids: selectedMcpIds,
        },
      });
      setName("");
      setDescription("");
      setSelectedSkillIds([]);
      setSelectedKbIds([]);
      setSelectedMcpIds([]);
      await onCreated(created);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "创建 Agent 失败");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/80 p-4 backdrop-blur-md">
      <div className="panel-surface animate-reveal flex max-h-[92vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl shadow-2xl">
        <div className="flex items-center justify-between border-b border-white/[0.07] bg-[#141418] px-6 py-4">
          <div>
            <div className="font-mono-tech text-[10px] tracking-[0.18em] text-amber-400">
              AGENT BLUEPRINT // WIZARD
            </div>
            <h2 className="font-display mt-0.5 text-2xl text-white">创建新 Agent</h2>
            <p className="text-xs text-zinc-400">
              从场景模板起步，一次性完成模型选择、Prompt 编排与资产挂载
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-white/10 bg-white/[0.03] px-3 py-1.5 text-xs text-zinc-300 transition hover:border-white/20 hover:text-white"
          >
            取消
          </button>
        </div>

        <form onSubmit={handleSubmit} className="flex-1 space-y-6 overflow-y-auto p-6">
          {/* 1. Scenario Templates */}
          <div>
            <div className="mb-2.5 flex items-center justify-between">
              <label className="font-mono-tech text-[11px] tracking-wider text-zinc-400 uppercase">
                01 // 选择场景模板（可自由修改下方全部配置）
              </label>
            </div>
            <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-5">
              {AGENT_TEMPLATES.map((tpl, idx) => {
                const active = templateId === tpl.id;
                return (
                  <button
                    key={tpl.id}
                    type="button"
                    onClick={() => applyTemplate(tpl.id)}
                    className={`rounded-xl border p-3 text-left transition ${
                      active
                        ? "border-amber-400/55 bg-amber-400/[0.1]"
                        : "border-white/[0.07] bg-[#0b0b0e] hover:border-white/20"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-mono-tech text-[10px] text-amber-400">
                        {String(idx + 1).padStart(2, "0")}
                      </span>
                      <span className="font-mono-tech rounded border border-white/10 bg-black/50 px-1.5 py-0.5 text-[9px] text-zinc-300">
                        {tpl.badge}
                      </span>
                    </div>
                    <div className="mt-1.5 truncate text-xs font-semibold text-white">
                      {tpl.name}
                    </div>
                    <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-zinc-400">
                      {tpl.description}
                    </p>
                  </button>
                );
              })}
            </div>
          </div>

          {/* 2. Basic Info + Model Selection */}
          <div className="grid gap-6 lg:grid-cols-2">
            <div className="space-y-3 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-4">
              <div className="font-mono-tech text-[11px] tracking-wider text-zinc-400 uppercase">
                02 // 基础身份信息
              </div>
              <div>
                <label className="mb-1 block text-xs text-zinc-300">Agent 名称 *</label>
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="例如：售后知识库客服、代码审查专家"
                  required
                  className="well-surface w-full rounded-lg px-3 py-2 text-sm text-white placeholder:text-zinc-600 focus:border-amber-400/50"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-zinc-300">职责描述</label>
                <input
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="简要描述该 Agent 服务的业务场景与能力边界"
                  className="well-surface w-full rounded-lg px-3 py-2 text-sm text-white placeholder:text-zinc-600 focus:border-amber-400/50"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-zinc-300">开场白（可选）</label>
                <input
                  value={openingMessage}
                  onChange={(e) => setOpeningMessage(e.target.value)}
                  placeholder="用户进入对话时展示的首条欢迎语"
                  className="well-surface w-full rounded-lg px-3 py-2 text-sm text-white placeholder:text-zinc-600 focus:border-amber-400/50"
                />
              </div>
            </div>

            <div className="space-y-3 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-4">
              <div className="flex items-center justify-between">
                <span className="font-mono-tech text-[11px] tracking-wider text-zinc-400 uppercase">
                  03 // 模型选择与生成风格
                </span>
                <button
                  type="button"
                  onClick={onOpenProviders}
                  className="text-xs text-amber-300 hover:text-amber-200"
                >
                  管理模型供应商 →
                </button>
              </div>

              {providers.length === 0 ? (
                <div className="rounded-lg border border-amber-400/35 bg-amber-400/[0.08] p-3 text-xs text-amber-200">
                  <p className="font-medium">尚未配置模型供应商</p>
                  <p className="mt-0.5 text-[11px] text-amber-200/80">
                    仍可先创建草稿，但需绑定模型供应商后才能在 Playground 运行对话。
                  </p>
                  <button
                    type="button"
                    onClick={onOpenProviders}
                    className="btn-gold mt-2 rounded-md px-3 py-1 text-xs"
                  >
                    立即添加供应商
                  </button>
                </div>
              ) : (
                <div>
                  <label className="mb-1 block text-xs text-zinc-300">模型供应商</label>
                  <select
                    value={providerId}
                    onChange={(e) => handleProviderChange(e.target.value)}
                    className="well-surface w-full rounded-lg px-3 py-2 text-sm text-white"
                  >
                    <option value="">暂不绑定（仅保存草稿）</option>
                    {providers.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({p.masked_api_key})
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div>
                <label className="mb-1 block text-xs text-zinc-300">主模型 Model ID</label>
                {selectedProvider && selectedProvider.default_models.length > 0 && (
                  <div className="mb-2 flex flex-wrap gap-1.5">
                    {selectedProvider.default_models.map((m) => (
                      <button
                        key={m}
                        type="button"
                        onClick={() => setModelName(m)}
                        className={`font-mono-tech rounded-md border px-2 py-0.5 text-[11px] transition ${
                          modelName === m
                            ? "border-amber-400/50 bg-amber-400/15 text-amber-200"
                            : "border-white/10 bg-[#141418] text-zinc-400 hover:text-zinc-200"
                        }`}
                      >
                        {m}
                      </button>
                    ))}
                  </div>
                )}
                <input
                  value={modelName}
                  onChange={(e) => setModelName(e.target.value)}
                  placeholder="例如 gpt-4o-mini / deepseek-chat / qwen-plus"
                  className="well-surface font-mono-tech w-full rounded-lg px-3 py-2 text-xs text-white"
                />
              </div>

              <div>
                <div className="mb-1.5 flex items-center justify-between text-xs text-zinc-300">
                  <span>
                    生成风格（T=
                    <span className="font-mono-tech text-amber-300">{temperature.toFixed(1)}</span>
                    ）
                  </span>
                  <span className="font-mono-tech text-[10px] text-zinc-500">
                    MAX_TOKENS={maxTokens} · STEPS={maxSteps}
                  </span>
                </div>
                <div className="grid grid-cols-3 gap-2">
                  {TEMP_PRESETS.map((preset) => (
                    <button
                      key={preset.label}
                      type="button"
                      onClick={() => setTemperature(preset.value)}
                      className={`rounded-lg border px-2.5 py-1.5 text-left transition ${
                        Math.abs(temperature - preset.value) < 0.05
                          ? "border-amber-400/50 bg-amber-400/12 text-amber-200"
                          : "border-white/[0.07] bg-[#141418] text-zinc-400 hover:border-white/15"
                      }`}
                    >
                      <div className="text-xs font-medium">
                        {preset.label} ({preset.value})
                      </div>
                      <div className="truncate text-[10px] text-zinc-500">{preset.desc}</div>
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>

          {/* 4. System Prompt Editor */}
          <div className="rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-4">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="font-mono-tech text-[11px] tracking-wider text-zinc-400 uppercase">
                  04 // 初始 SYSTEM PROMPT
                </span>
                {detectedVariables.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1">
                    <span className="text-[11px] text-zinc-500">检测到变量：</span>
                    {detectedVariables.map((v) => (
                      <span
                        key={v}
                        className="font-mono-tech rounded border border-amber-400/30 bg-amber-400/10 px-1.5 py-0.5 text-[10px] text-amber-300"
                      >
                        {`{{${v}}}`}
                      </span>
                    ))}
                  </div>
                )}
              </div>
              <span className="font-mono-tech text-[11px] text-zinc-500">
                {systemPrompt.length} CHARS · ~{estimatePromptTokens(systemPrompt)} TOKENS
              </span>
            </div>
            <textarea
              value={systemPrompt}
              onChange={(e) => setSystemPrompt(e.target.value)}
              rows={7}
              placeholder="定义 Agent 的角色、目标、输出规范和工具使用策略，支持 {{variable}} 动态变量"
              className="well-surface font-mono-tech w-full rounded-lg p-3 text-xs leading-relaxed text-zinc-100 placeholder:text-zinc-600 focus:border-amber-400/50"
            />
          </div>

          {/* 5. Optional quick asset mount */}
          {(skills.length > 0 || knowledgeBases.length > 0 || mcpServers.length > 0) && (
            <div className="rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-4">
              <div className="font-mono-tech mb-2.5 text-[11px] tracking-wider text-zinc-400 uppercase">
                05 // 快速挂载已有资产（可选，创建后仍可在工作台调整）
              </div>
              <div className="grid gap-3 md:grid-cols-3">
                <div>
                  <div className="mb-1.5 text-xs text-teal-300">Skills ({skills.length})</div>
                  <div className="flex flex-wrap gap-1.5">
                    {skills.map((s) => (
                      <button
                        key={s.id}
                        type="button"
                        onClick={() => toggleId(selectedSkillIds, setSelectedSkillIds, s.id)}
                        className={`rounded-md border px-2 py-1 text-xs transition ${
                          selectedSkillIds.includes(s.id)
                            ? "border-teal-400/50 bg-teal-400/15 text-teal-200"
                            : "border-white/10 bg-[#141418] text-zinc-400"
                        }`}
                      >
                        {s.name}
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="mb-1.5 text-xs text-sky-300">
                    知识库 ({knowledgeBases.length})
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {knowledgeBases.map((kb) => (
                      <button
                        key={kb.id}
                        type="button"
                        onClick={() => toggleId(selectedKbIds, setSelectedKbIds, kb.id)}
                        className={`rounded-md border px-2 py-1 text-xs transition ${
                          selectedKbIds.includes(kb.id)
                            ? "border-sky-400/50 bg-sky-400/15 text-sky-200"
                            : "border-white/10 bg-[#141418] text-zinc-400"
                        }`}
                      >
                        {kb.name}
                      </button>
                    ))}
                  </div>
                </div>
                <div>
                  <div className="mb-1.5 text-xs text-amber-300">
                    MCP Servers ({mcpServers.length})
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {mcpServers.map((m) => (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() => toggleId(selectedMcpIds, setSelectedMcpIds, m.id)}
                        className={`rounded-md border px-2 py-1 text-xs transition ${
                          selectedMcpIds.includes(m.id)
                            ? "border-amber-400/50 bg-amber-400/15 text-amber-200"
                            : "border-white/10 bg-[#141418] text-zinc-400"
                        }`}
                      >
                        {m.name}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          )}

          {error && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {error}
            </div>
          )}

          <div className="flex items-center justify-end gap-3 border-t border-white/[0.07] pt-4">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-white/10 px-4 py-2 text-xs text-zinc-300 hover:bg-white/[0.04]"
            >
              取消
            </button>
            <button type="submit" disabled={submitting} className="btn-gold rounded-lg px-5 py-2 text-xs">
              {submitting ? "创建中..." : "创建并进入编排工作台"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
