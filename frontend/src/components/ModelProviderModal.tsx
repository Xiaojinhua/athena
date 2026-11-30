"use client";

import { useEffect, useState } from "react";
import { athenaApi, type ModelProviderItem } from "@/lib/api";
import { PROVIDER_PRESETS } from "@/lib/agent-presets";

interface ModelProviderModalProps {
  open: boolean;
  token: string;
  providers: ModelProviderItem[];
  onClose: () => void;
  onChanged: (createdOrUpdated?: ModelProviderItem) => Promise<void> | void;
}

export function ModelProviderModal({
  open,
  token,
  providers,
  onClose,
  onChanged,
}: ModelProviderModalProps) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [selectedPresetId, setSelectedPresetId] = useState<string>("openai");
  const [name, setName] = useState("OpenAI");
  const [baseUrl, setBaseUrl] = useState("https://api.openai.com/v1");
  const [apiKey, setApiKey] = useState("");
  const [defaultModels, setDefaultModels] = useState<string[]>(["gpt-4o-mini", "gpt-4o"]);
  const [modelInput, setModelInput] = useState("");
  const [rpm, setRpm] = useState(600);
  const [tpm, setTpm] = useState(200000);
  const [saving, setSaving] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
  }, [open]);

  if (!open) return null;

  function applyPreset(presetId: string) {
    const preset = PROVIDER_PRESETS.find((p) => p.id === presetId);
    if (!preset) return;
    setSelectedPresetId(preset.id);
    if (!editingId) {
      setName(preset.label);
    }
    setBaseUrl(preset.base_url);
    if (preset.default_models.length > 0) {
      setDefaultModels([...preset.default_models]);
    }
  }

  function startCreate() {
    setEditingId(null);
    setError(null);
    setApiKey("");
    setRpm(600);
    setTpm(200000);
    applyPreset("openai");
  }

  function startEdit(p: ModelProviderItem) {
    setEditingId(p.id);
    setError(null);
    setName(p.name);
    setBaseUrl(p.base_url);
    setApiKey("");
    setDefaultModels([...p.default_models]);
    setRpm(p.rate_limit_rpm);
    setTpm(p.rate_limit_tpm);
    const matched = PROVIDER_PRESETS.find((preset) => preset.base_url === p.base_url);
    setSelectedPresetId(matched?.id ?? "custom");
  }

  function addModelTag(raw?: string) {
    const val = (raw ?? modelInput).trim();
    if (!val) return;
    if (!defaultModels.includes(val)) {
      setDefaultModels((prev) => [...prev, val]);
    }
    if (!raw) setModelInput("");
  }

  function removeModelTag(model: string) {
    setDefaultModels((prev) => prev.filter((m) => m !== model));
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!name.trim()) {
      setError("请填写供应商名称");
      return;
    }
    if (!baseUrl.trim()) {
      setError("请填写 API Base URL");
      return;
    }
    if (!editingId && !apiKey.trim()) {
      setError("新增供应商时必须填写 API Key");
      return;
    }

    const finalModels = [...defaultModels];
    if (modelInput.trim() && !finalModels.includes(modelInput.trim())) {
      finalModels.push(modelInput.trim());
    }

    setSaving(true);
    try {
      let result: ModelProviderItem;
      if (editingId) {
        result = await athenaApi.updateModelProvider(token, editingId, {
          name: name.trim(),
          base_url: baseUrl.trim(),
          ...(apiKey.trim() ? { api_key: apiKey.trim() } : {}),
          default_models: finalModels,
          rate_limit_rpm: rpm,
          rate_limit_tpm: tpm,
        });
      } else {
        result = await athenaApi.createModelProvider(token, {
          name: name.trim(),
          provider_type: "openai_compatible",
          base_url: baseUrl.trim(),
          api_key: apiKey.trim(),
          default_models: finalModels,
          rate_limit_rpm: rpm,
          rate_limit_tpm: tpm,
        });
      }
      setModelInput("");
      setApiKey("");
      await onChanged(result);
      if (!editingId) {
        setEditingId(result.id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存模型供应商失败");
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(providerId: string) {
    setDeletingId(providerId);
    setError(null);
    try {
      await athenaApi.deleteModelProvider(token, providerId);
      if (editingId === providerId) {
        startCreate();
      }
      await onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除供应商失败");
    } finally {
      setDeletingId(null);
    }
  }

  const editingProvider = providers.find((p) => p.id === editingId) || null;
  const currentPreset = PROVIDER_PRESETS.find((p) => p.id === selectedPresetId);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-md">
      <div className="panel-surface animate-reveal flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl shadow-2xl">
        <div className="flex items-center justify-between border-b border-white/[0.07] bg-[#141418] px-6 py-4">
          <div>
            <div className="font-mono-tech text-[10px] tracking-[0.18em] text-amber-400">
              MODEL GATEWAY // CREDENTIALS
            </div>
            <h2 className="font-display mt-0.5 text-2xl text-white">模型供应商与凭证管理</h2>
            <p className="text-xs text-zinc-400">
              配置 OpenAI 兼容模型网关（密钥采用 AES-GCM 加密存储，列表仅展示脱敏前缀）
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-white/10 bg-white/[0.03] px-3 py-1.5 text-xs text-zinc-300 transition hover:border-white/20 hover:text-white"
          >
            关闭
          </button>
        </div>

        <div className="grid flex-1 overflow-y-auto md:grid-cols-12">
          {/* Left: Provider list */}
          <div className="border-b border-white/[0.07] bg-[#09090c] p-4 md:col-span-5 md:border-r md:border-b-0">
            <div className="mb-3 flex items-center justify-between">
              <span className="font-mono-tech text-[10px] tracking-wider text-zinc-400 uppercase">
                PROVIDERS ({providers.length})
              </span>
              <button
                type="button"
                onClick={startCreate}
                className="rounded-md border border-amber-400/35 bg-amber-400/12 px-2.5 py-1 text-[11px] font-medium text-amber-200 hover:bg-amber-400/20"
              >
                + 新增供应商
              </button>
            </div>

            {providers.length === 0 ? (
              <div className="rounded-xl border border-dashed border-white/10 p-6 text-center">
                <p className="text-xs text-zinc-400">尚未添加任何模型供应商</p>
                <p className="mt-1 text-[11px] text-zinc-500">
                  在右侧选择预设或填写兼容网关后即可为 Agent 绑定模型
                </p>
              </div>
            ) : (
              <div className="space-y-2">
                {providers.map((p) => {
                  const active = editingId === p.id;
                  return (
                    <div
                      key={p.id}
                      onClick={() => startEdit(p)}
                      className={`cursor-pointer rounded-xl border p-3 transition ${
                        active
                          ? "border-amber-400/50 bg-amber-400/[0.08]"
                          : "border-white/[0.07] bg-[#131317] hover:border-white/15"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="truncate text-sm font-medium text-white">{p.name}</div>
                          <div className="font-mono-tech truncate text-[10px] text-zinc-400">
                            {p.base_url}
                          </div>
                        </div>
                        <button
                          type="button"
                          disabled={deletingId === p.id}
                          onClick={(e) => {
                            e.stopPropagation();
                            handleDelete(p.id);
                          }}
                          className="shrink-0 rounded px-1.5 py-0.5 text-[11px] text-rose-400 hover:bg-rose-500/10"
                        >
                          {deletingId === p.id ? "删除中" : "删除"}
                        </button>
                      </div>
                      <div className="font-mono-tech mt-2 flex flex-wrap items-center gap-1.5 text-[10px]">
                        <span className="rounded border border-white/10 bg-black/50 px-1.5 py-0.5 text-zinc-300">
                          {p.masked_api_key}
                        </span>
                        <span className="rounded border border-white/10 bg-black/50 px-1.5 py-0.5 text-zinc-400">
                          {p.default_models.length} MODELS
                        </span>
                        <span className="rounded border border-white/10 bg-black/50 px-1.5 py-0.5 text-teal-300">
                          {p.rate_limit_rpm} RPM
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Right: Create / Edit form */}
          <form onSubmit={handleSubmit} className="space-y-4 bg-[#111114] p-6 md:col-span-7">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-white">
                {editingId ? `编辑供应商：${editingProvider?.name}` : "接入新模型供应商"}
              </h3>
              {editingId && (
                <button
                  type="button"
                  onClick={startCreate}
                  className="text-xs text-amber-300 hover:text-amber-200"
                >
                  切换为新建
                </button>
              )}
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-medium text-zinc-300">
                快速填充厂商预设
              </label>
              <div className="flex flex-wrap gap-1.5">
                {PROVIDER_PRESETS.map((preset) => (
                  <button
                    key={preset.id}
                    type="button"
                    onClick={() => applyPreset(preset.id)}
                    className={`rounded-lg border px-2.5 py-1 text-xs transition ${
                      selectedPresetId === preset.id
                        ? "border-amber-400/50 bg-amber-400/15 text-amber-200"
                        : "border-white/10 bg-[#0b0b0e] text-zinc-400 hover:text-zinc-200"
                    }`}
                  >
                    {preset.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs text-zinc-300">供应商名称</label>
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="例如 DeepSeek Prod"
                  className="well-surface w-full rounded-lg px-3 py-2 text-sm text-white"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-zinc-300">
                  API Key {editingId ? "(留空则保持原密钥不变)" : "(必填)"}
                </label>
                <input
                  type="password"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder={editingProvider ? `当前：${editingProvider.masked_api_key}` : "sk-..."}
                  className="well-surface w-full rounded-lg px-3 py-2 text-sm text-white"
                />
              </div>
            </div>

            <div>
              <label className="mb-1 block text-xs text-zinc-300">
                Base URL（OpenAI 兼容接口地址）
              </label>
              <input
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
                placeholder="https://api.openai.com/v1"
                className="well-surface font-mono-tech w-full rounded-lg px-3 py-2 text-xs text-white"
              />
            </div>

            <div>
              <div className="mb-1 flex items-center justify-between">
                <label className="text-xs text-zinc-300">可用模型列表（供 Agent 下拉选择）</label>
                {currentPreset && currentPreset.default_models.length > 0 && (
                  <button
                    type="button"
                    onClick={() => {
                      const merged = Array.from(
                        new Set([...defaultModels, ...currentPreset.default_models]),
                      );
                      setDefaultModels(merged);
                    }}
                    className="text-[11px] text-amber-300 hover:text-amber-200"
                  >
                    + 一键填入{currentPreset.label}常用模型
                  </button>
                )}
              </div>
              <div className="mb-2 flex flex-wrap gap-1.5">
                {defaultModels.map((m) => (
                  <span
                    key={m}
                    className="font-mono-tech inline-flex items-center gap-1 rounded-md border border-white/10 bg-[#0b0b0e] px-2 py-1 text-xs text-zinc-200"
                  >
                    {m}
                    <button
                      type="button"
                      onClick={() => removeModelTag(m)}
                      className="text-zinc-500 hover:text-rose-400"
                      aria-label={`移除 ${m}`}
                    >
                      ×
                    </button>
                  </span>
                ))}
                {defaultModels.length === 0 && (
                  <span className="text-xs text-zinc-500">暂无预设模型，可在下方添加</span>
                )}
              </div>
              <div className="flex gap-2">
                <input
                  value={modelInput}
                  onChange={(e) => setModelInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      addModelTag();
                    }
                  }}
                  placeholder="输入模型 ID 后按回车添加，如 gpt-4o-mini"
                  className="well-surface font-mono-tech flex-1 rounded-lg px-3 py-1.5 text-xs text-white"
                />
                <button
                  type="button"
                  onClick={() => addModelTag()}
                  className="rounded-lg border border-white/10 bg-white/[0.05] px-3 py-1.5 text-xs text-zinc-200 hover:border-amber-400/40"
                >
                  添加模型
                </button>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="mb-1 block text-xs text-zinc-300">速率限制 RPM</label>
                <input
                  type="number"
                  min={1}
                  value={rpm}
                  onChange={(e) => setRpm(Math.max(1, Number(e.target.value) || 1))}
                  className="well-surface font-mono-tech w-full rounded-lg px-3 py-1.5 text-sm text-white"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-zinc-300">Token 限制 TPM</label>
                <input
                  type="number"
                  min={1}
                  value={tpm}
                  onChange={(e) => setTpm(Math.max(1, Number(e.target.value) || 1))}
                  className="well-surface font-mono-tech w-full rounded-lg px-3 py-1.5 text-sm text-white"
                />
              </div>
            </div>

            {error && (
              <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                {error}
              </div>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-lg border border-white/10 px-4 py-2 text-xs text-zinc-300 hover:bg-white/[0.04]"
              >
                取消
              </button>
              <button type="submit" disabled={saving} className="btn-gold rounded-lg px-4 py-2 text-xs">
                {saving ? "保存中..." : editingId ? "更新供应商配置" : "保存并启用供应商"}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}
