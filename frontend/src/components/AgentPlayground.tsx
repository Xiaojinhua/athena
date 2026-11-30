"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { athenaApi, type AgentDraftConfig, type AgentItem } from "@/lib/api";
import { extractPromptVariables } from "@/lib/agent-presets";

interface ToolTraceItem {
  id: string;
  step?: number;
  toolName: string;
  source: string;
  arguments?: unknown;
  status: "running" | "ok" | "error";
  latencyMs?: number;
  resultPreview?: string;
}

interface ChatTurnMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  error?: string;
  steps: number[];
  tools: ToolTraceItem[];
  ttftMs?: number | null;
  totalLatencyMs?: number;
  usage?: {
    prompt_tokens?: number;
    completion_tokens?: number;
    total_tokens?: number;
  };
}

interface AgentPlaygroundProps {
  token: string;
  agent: AgentItem;
  draft: AgentDraftConfig;
  isDirty: boolean;
  onAutoSave: () => Promise<boolean>;
  onAfterRun: () => Promise<void> | void;
  onJumpToModelTab: () => void;
}

export function AgentPlayground({
  token,
  agent,
  draft,
  isDirty,
  onAutoSave,
  onAfterRun,
  onJumpToModelTab,
}: AgentPlaygroundProps) {
  const [messages, setMessages] = useState<ChatTurnMessage[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [autoSaveBeforeRun, setAutoSaveBeforeRun] = useState(true);
  const [streaming, setStreaming] = useState(false);
  const [showVars, setShowVars] = useState(true);
  const [varValues, setVarValues] = useState<Record<string, string>>({});
  const [expandedTools, setExpandedTools] = useState<Record<string, boolean>>({});
  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const promptVars = useMemo(() => extractPromptVariables(draft.system_prompt), [draft.system_prompt]);

  useEffect(() => {
    abortRef.current?.abort();
    setMessages([]);
    setSessionId(null);
    setStreaming(false);
  }, [agent.id]);

  useEffect(() => {
    setVarValues((prev) => {
      const next: Record<string, string> = {};
      for (const name of promptVars) {
        const defaultVal = draft.variables_schema[name]?.default_value ?? "";
        next[name] = prev[name] !== undefined && prev[name] !== "" ? prev[name] : defaultVal;
      }
      return next;
    });
  }, [promptVars, draft.variables_schema]);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, streaming]);

  function handleNewSession() {
    abortRef.current?.abort();
    setMessages([]);
    setSessionId(null);
    setStreaming(false);
  }

  function handleStop() {
    abortRef.current?.abort();
    setStreaming(false);
  }

  async function sendMessage(overrideText?: string) {
    const text = (overrideText ?? input).trim();
    if (!text || streaming) return;

    if (!draft.model_provider_id) {
      setMessages((prev) => [
        ...prev,
        {
          id: `err-${Date.now()}`,
          role: "assistant",
          content: "",
          error: "当前 Agent 尚未绑定模型供应商，请先在中间栏「02 模型与推理」中选择模型供应商。",
          steps: [],
          tools: [],
        },
      ]);
      onJumpToModelTab();
      return;
    }

    if (isDirty && autoSaveBeforeRun) {
      const ok = await onAutoSave();
      if (!ok) return;
    }

    if (!overrideText) setInput("");

    const userMsgId = `u-${Date.now()}`;
    const assistantMsgId = `a-${Date.now() + 1}`;

    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: "user", content: text, steps: [], tools: [] },
      { id: assistantMsgId, role: "assistant", content: "", steps: [], tools: [] },
    ]);

    const controller = new AbortController();
    abortRef.current = controller;
    setStreaming(true);

    const payloadVars: Record<string, string> = {};
    for (const v of promptVars) {
      const val = varValues[v] ?? draft.variables_schema[v]?.default_value ?? "";
      if (val !== "") payloadVars[v] = val;
    }

    let currentStep = 0;

    try {
      await athenaApi.streamPlaygroundChat(
        token,
        agent.id,
        {
          message: text,
          session_id: sessionId,
          variables: payloadVars,
        },
        (ev) => {
          if (ev.event === "meta" && typeof ev.data.session_id === "string") {
            setSessionId(ev.data.session_id);
          } else if (ev.event === "step_start") {
            currentStep = Number(ev.data.step || currentStep + 1);
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId && !m.steps.includes(currentStep)
                  ? { ...m, steps: [...m.steps, currentStep] }
                  : m,
              ),
            );
          } else if (ev.event === "tool_call_start") {
            const callId = String(ev.data.call_id || `${Date.now()}`);
            const item: ToolTraceItem = {
              id: callId,
              step: currentStep || 1,
              toolName: String(ev.data.tool_name || "tool"),
              source: String(ev.data.source || "unknown"),
              arguments: ev.data.arguments,
              status: "running",
            };
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId ? { ...m, tools: [...m.tools, item] } : m,
              ),
            );
          } else if (ev.event === "tool_call_result") {
            const callId = String(ev.data.call_id || "");
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? {
                      ...m,
                      tools: m.tools.map((t) =>
                        t.id === callId
                          ? {
                              ...t,
                              status: ev.data.status === "error" ? "error" : "ok",
                              latencyMs: Number(ev.data.latency_ms ?? 0),
                              resultPreview: String(ev.data.result_preview || ""),
                            }
                          : t,
                      ),
                    }
                  : m,
              ),
            );
          } else if (ev.event === "token") {
            const delta = String(ev.data.delta || "");
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId ? { ...m, content: m.content + delta } : m,
              ),
            );
          } else if (ev.event === "done") {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? {
                      ...m,
                      ttftMs: typeof ev.data.ttft_ms === "number" ? ev.data.ttft_ms : null,
                      totalLatencyMs:
                        typeof ev.data.total_latency_ms === "number"
                          ? ev.data.total_latency_ms
                          : undefined,
                      usage: (ev.data.usage as ChatTurnMessage["usage"]) || undefined,
                    }
                  : m,
              ),
            );
          } else if (ev.event === "error") {
            const msg = String(ev.data.message || "执行出错");
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantMsgId ? { ...m, error: msg } : m)),
            );
          }
        },
        controller.signal,
      );
      await onAfterRun();
    } catch (err) {
      if ((err as { name?: string })?.name === "AbortError") {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId
              ? { ...m, error: m.content ? "已手动停止生成" : "已取消本次请求" }
              : m,
          ),
        );
      } else {
        const msg = err instanceof Error ? err.message : String(err);
        setMessages((prev) =>
          prev.map((m) => (m.id === assistantMsgId ? { ...m, error: msg } : m)),
        );
      }
    } finally {
      setStreaming(false);
      abortRef.current = null;
    }
  }

  return (
    <div className="panel-surface flex h-full flex-col overflow-hidden rounded-xl">
      {/* Telemetry Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.07] bg-[#141418] px-4 py-3">
        <div>
          <div className="flex items-center gap-2">
            <span className="h-1.5 w-1.5 rounded-full bg-teal-400" />
            <h3 className="text-xs font-semibold tracking-wide text-white uppercase">
              Playground 调试台
            </h3>
            {sessionId && (
              <span className="font-mono-tech rounded border border-white/10 bg-black/40 px-1.5 py-0.5 text-[10px] text-zinc-400">
                {sessionId.slice(0, 8)}
              </span>
            )}
          </div>
          <p className="font-mono-tech mt-0.5 text-[10px] text-zinc-400">
            <span className="text-amber-300">{draft.model_name}</span> · T=
            {draft.temperature.toFixed(1)} · STEPS={draft.max_steps}
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <label className="flex cursor-pointer items-center gap-1.5 text-[11px] text-zinc-400 hover:text-zinc-200">
            <input
              type="checkbox"
              checked={autoSaveBeforeRun}
              onChange={(e) => setAutoSaveBeforeRun(e.target.checked)}
              className="accent-[#e5a93c]"
            />
            自动保存草稿
          </label>
          <button
            type="button"
            onClick={handleNewSession}
            className="rounded-md border border-white/10 bg-white/[0.03] px-2.5 py-1 text-[11px] text-zinc-300 transition hover:border-white/20 hover:text-white"
          >
            重置会话
          </button>
        </div>
      </div>

      {/* Variables Debug Drawer */}
      {promptVars.length > 0 && (
        <div className="border-b border-white/[0.07] bg-[#0d0d10] px-4 py-2.5">
          <button
            type="button"
            onClick={() => setShowVars((v) => !v)}
            className="flex w-full items-center justify-between text-xs font-medium text-amber-300"
          >
            <span className="font-mono-tech text-[11px] tracking-wider">
              RUNTIME VARIABLES ({promptVars.length})
            </span>
            <span className="font-mono-tech text-[10px] text-zinc-500">
              {showVars ? "COLLAPSE ▲" : "EXPAND ▼"}
            </span>
          </button>
          {showVars && (
            <div className="mt-2.5 grid gap-2 sm:grid-cols-2">
              {promptVars.map((name) => {
                const spec = draft.variables_schema[name];
                return (
                  <div key={name} className="space-y-1">
                    <label className="font-mono-tech flex items-center gap-1 text-[10px] text-zinc-400">
                      <span className="text-amber-300">{`{{${name}}}`}</span>
                      {spec?.required && <span className="text-rose-400">*</span>}
                      {spec?.description && (
                        <span className="truncate font-sans text-[10px] text-zinc-500">
                          {spec.description}
                        </span>
                      )}
                    </label>
                    <input
                      value={varValues[name] ?? ""}
                      onChange={(e) =>
                        setVarValues((prev) => ({ ...prev, [name]: e.target.value }))
                      }
                      placeholder={
                        spec?.default_value ? `default: ${spec.default_value}` : "输入调试值"
                      }
                      className="well-surface font-mono-tech w-full rounded px-2 py-1 text-[11px] text-zinc-100 placeholder:text-zinc-600 focus:border-amber-400/50"
                    />
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Dot-Matrix Message Viewport */}
      <div ref={scrollRef} className="bg-dot-matrix flex-1 space-y-4 overflow-y-auto p-4">
        {!draft.model_provider_id && (
          <div className="rounded-lg border border-amber-400/35 bg-amber-400/[0.08] p-3 text-xs text-amber-200">
            <div className="font-semibold">尚未绑定模型供应商</div>
            <p className="mt-0.5 text-[11px] text-amber-200/80">
              请在中间栏「02 模型与推理」选择模型供应商并保存草稿，即可在此实时流式测试。
            </p>
          </div>
        )}

        {messages.length === 0 && (
          <div className="space-y-4 pt-2">
            {draft.opening_message ? (
              <div className="panel-surface rounded-xl p-4 text-sm text-zinc-200">
                <div className="font-mono-tech mb-1.5 text-[10px] tracking-[0.16em] text-amber-400">
                  OPENING MESSAGE
                </div>
                <p className="whitespace-pre-wrap leading-relaxed">{draft.opening_message}</p>
              </div>
            ) : (
              <div className="rounded-xl border border-dashed border-white/10 bg-black/30 p-6 text-center text-xs text-zinc-500">
                在下方输入测试指令，实时观察 ReAct 推理轨迹、工具调度耗时与流式输出效果。
              </div>
            )}

            {draft.suggested_questions.length > 0 && (
              <div className="space-y-2">
                <div className="font-mono-tech text-[10px] tracking-[0.14em] text-zinc-500">
                  SUGGESTED PROMPTS
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {draft.suggested_questions.map((q, idx) => (
                    <button
                      key={`${q}-${idx}`}
                      type="button"
                      disabled={streaming}
                      onClick={() => sendMessage(q)}
                      className="rounded-lg border border-white/10 bg-[#141418] px-2.5 py-1.5 text-left text-xs text-zinc-300 transition hover:border-amber-400/50 hover:text-white disabled:opacity-50"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {messages.map((msg) => {
          if (msg.role === "user") {
            return (
              <div key={msg.id} className="flex justify-end">
                <div className="max-w-[85%] rounded-xl rounded-br-xs border border-amber-400/35 bg-amber-400/[0.09] px-3.5 py-2.5 text-sm text-zinc-100">
                  <div className="whitespace-pre-wrap">{msg.content}</div>
                </div>
              </div>
            );
          }

          return (
            <div key={msg.id} className="space-y-2.5">
              {(msg.steps.length > 0 || msg.tools.length > 0) && (
                <div className="rounded-xl border border-white/[0.08] bg-[#111114]/95 p-3">
                  <div className="font-mono-tech mb-2 flex items-center justify-between text-[10px] text-zinc-400">
                    <span>
                      REACT TRACE · {msg.steps.length || 1} STEP · {msg.tools.length} CALLS
                    </span>
                  </div>
                  <div className="space-y-2 border-l border-white/15 pl-3">
                    {msg.tools.map((tool) => {
                      const isOpen = Boolean(expandedTools[tool.id]);
                      return (
                        <div
                          key={tool.id}
                          className="relative rounded-lg border border-white/[0.07] bg-[#0a0a0d] text-xs"
                        >
                          <span
                            className={`absolute top-3 -left-[16px] h-2 w-2 rounded-full border border-[#09090b] ${
                              tool.status === "running"
                                ? "bg-amber-400"
                                : tool.status === "error"
                                  ? "bg-rose-400"
                                  : "bg-teal-400"
                            }`}
                          />
                          <button
                            type="button"
                            onClick={() =>
                              setExpandedTools((prev) => ({ ...prev, [tool.id]: !isOpen }))
                            }
                            className="flex w-full items-center justify-between gap-2 px-2.5 py-2 text-left"
                          >
                            <div className="flex min-w-0 items-center gap-2">
                              <span
                                className={`font-mono-tech rounded px-1.5 py-0.5 text-[9px] font-semibold uppercase ${
                                  tool.source === "skill"
                                    ? "bg-teal-400/15 text-teal-300"
                                    : tool.source === "rag"
                                      ? "bg-sky-400/15 text-sky-300"
                                      : "bg-amber-400/15 text-amber-300"
                                }`}
                              >
                                {tool.source}
                              </span>
                              <span className="font-mono-tech truncate text-[11px] text-zinc-200">
                                {tool.toolName}
                              </span>
                            </div>
                            <div className="font-mono-tech flex shrink-0 items-center gap-2 text-[10px]">
                              <span
                                className={
                                  tool.status === "running"
                                    ? "text-amber-300"
                                    : tool.status === "error"
                                      ? "text-rose-400"
                                      : "text-teal-300"
                                }
                              >
                                {tool.status === "running"
                                  ? "RUNNING"
                                  : tool.status === "error"
                                    ? "ERR"
                                    : `${tool.latencyMs ?? 0}ms`}
                              </span>
                              <span className="text-zinc-600">{isOpen ? "▲" : "▼"}</span>
                            </div>
                          </button>
                          {isOpen && (
                            <div className="font-mono-tech space-y-1.5 border-t border-white/[0.06] px-2.5 py-2 text-[10px] text-zinc-300">
                              <div>
                                <span className="text-zinc-500">ARGS // </span>
                                {JSON.stringify(tool.arguments ?? {})}
                              </div>
                              {tool.resultPreview && (
                                <div className="max-h-28 overflow-y-auto whitespace-pre-wrap text-zinc-400">
                                  <span className="text-zinc-500">OUT  // </span>
                                  {tool.resultPreview}
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              <div className="panel-surface rounded-xl rounded-bl-xs px-4 py-3 text-sm text-zinc-200">
                {msg.content ? (
                  <pre className="whitespace-pre-wrap font-sans leading-relaxed">
                    {msg.content}
                  </pre>
                ) : !msg.error ? (
                  <span className="font-mono-tech text-xs text-zinc-500">
                    STREAMING RESPONSE...
                  </span>
                ) : null}

                {msg.error && (
                  <div className="mt-2 rounded-lg border border-rose-500/35 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                    {msg.error}
                  </div>
                )}

                {(msg.totalLatencyMs !== undefined || msg.usage) && (
                  <div className="font-mono-tech mt-2.5 flex flex-wrap gap-4 border-t border-white/[0.06] pt-2 text-[10px] text-zinc-500">
                    {msg.ttftMs !== undefined && msg.ttftMs !== null && (
                      <span>TTFT {msg.ttftMs} ms</span>
                    )}
                    {msg.totalLatencyMs !== undefined && (
                      <span>LATENCY {msg.totalLatencyMs} ms</span>
                    )}
                    {msg.usage?.total_tokens !== undefined && (
                      <span>TOKENS {msg.usage.total_tokens}</span>
                    )}
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {/* Command Input */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          sendMessage();
        }}
        className="border-t border-white/[0.07] bg-[#111114] p-3"
      >
        <div className="flex gap-2">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                sendMessage();
              }
            }}
            rows={2}
            placeholder="输入测试消息（Enter 发送，Shift+Enter 换行）..."
            className="well-surface flex-1 resize-none rounded-lg px-3 py-2 text-sm text-white placeholder:text-zinc-600 focus:border-amber-400/50"
          />
          {streaming ? (
            <button
              type="button"
              onClick={handleStop}
              className="self-end rounded-lg border border-rose-500/40 bg-rose-500/15 px-4 py-2 text-xs font-semibold text-rose-300 hover:bg-rose-500/25"
            >
              停止
            </button>
          ) : (
            <button
              type="submit"
              disabled={!input.trim()}
              className="btn-gold self-end rounded-lg px-4 py-2 text-xs"
            >
              发送
            </button>
          )}
        </div>
      </form>
    </div>
  );
}
