"use client";

import { useEffect, useState } from "react";
import {
  athenaApi,
  type DocumentItem,
  type KnowledgeBaseItem,
  type MCPServerItem,
  type SkillItem,
} from "@/lib/api";

interface AssetsManagerProps {
  token: string;
  skills: SkillItem[];
  knowledgeBases: KnowledgeBaseItem[];
  mcpServers: MCPServerItem[];
  onRefresh: () => Promise<void>;
}

function toValidSlug(input: string): string {
  const cleaned = input
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9_-]+/g, "-")
    .replace(/^[^a-z0-9]+|[-_]+$/g, "");
  return cleaned || "custom-skill";
}

export function AssetsManager({
  token,
  skills,
  knowledgeBases,
  mcpServers,
  onRefresh,
}: AssetsManagerProps) {
  const [error, setError] = useState<string | null>(null);

  // Skill form
  const [skillName, setSkillName] = useState("");
  const [skillSlug, setSkillSlug] = useState("");
  const [slugTouched, setSlugTouched] = useState(false);
  const [skillDesc, setSkillDesc] = useState("");
  const [skillMd, setSkillMd] = useState("# 操作步骤\n1. 先确认用户意图\n2. 按规范执行任务");
  const [creatingSkill, setCreatingSkill] = useState(false);

  // Knowledge base & doc form
  const [kbName, setKbName] = useState("");
  const [kbDesc, setKbDesc] = useState("");
  const [kbChunkSize, setKbChunkSize] = useState(512);
  const [creatingKb, setCreatingKb] = useState(false);
  const [selectedKbId, setSelectedKbId] = useState<string>("");
  const [kbDocs, setKbDocs] = useState<DocumentItem[]>([]);
  const [docFilename, setDocFilename] = useState("guide.md");
  const [docContent, setDocContent] = useState("");
  const [ingestingDoc, setIngestingDoc] = useState(false);

  // MCP form
  const [mcpName, setMcpName] = useState("");
  const [mcpUrl, setMcpUrl] = useState("");
  const [mcpTransport, setMcpTransport] = useState<"streamable_http" | "sse">("streamable_http");
  const [creatingMcp, setCreatingMcp] = useState(false);
  const [syncingId, setSyncingId] = useState<string | null>(null);

  useEffect(() => {
    if (!selectedKbId && knowledgeBases.length > 0) {
      setSelectedKbId(knowledgeBases[0].id);
    }
  }, [knowledgeBases, selectedKbId]);

  useEffect(() => {
    if (!selectedKbId) {
      setKbDocs([]);
      return;
    }
    athenaApi
      .listDocuments(token, selectedKbId)
      .then(setKbDocs)
      .catch(() => setKbDocs([]));
  }, [token, selectedKbId]);

  async function handleCreateSkill(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const finalSlug = (slugTouched ? skillSlug : toValidSlug(skillName)).trim();
    if (!/^[a-z0-9][a-z0-9_-]*$/.test(finalSlug)) {
      setError("Skill Slug 只能包含小写字母、数字、连字符和下划线，且以字母或数字开头");
      return;
    }
    setCreatingSkill(true);
    try {
      await athenaApi.createSkill(token, {
        name: skillName.trim(),
        slug: finalSlug,
        description: skillDesc.trim(),
        instructions_md: skillMd.trim(),
      });
      setSkillName("");
      setSkillSlug("");
      setSlugTouched(false);
      setSkillDesc("");
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "创建 Skill 失败");
    } finally {
      setCreatingSkill(false);
    }
  }

  async function handleCreateKb(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!kbName.trim()) return;
    setCreatingKb(true);
    try {
      const created = await athenaApi.createKnowledgeBase(token, {
        name: kbName.trim(),
        description: kbDesc.trim(),
        chunk_size: kbChunkSize,
      });
      setKbName("");
      setKbDesc("");
      setSelectedKbId(created.id);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "创建知识库失败");
    } finally {
      setCreatingKb(false);
    }
  }

  async function handleIngestDoc(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedKbId || !docFilename.trim() || !docContent.trim()) return;
    setError(null);
    setIngestingDoc(true);
    try {
      await athenaApi.ingestDocument(token, selectedKbId, {
        filename: docFilename.trim(),
        content: docContent,
      });
      setDocContent("");
      setKbDocs(await athenaApi.listDocuments(token, selectedKbId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "写入文档失败");
    } finally {
      setIngestingDoc(false);
    }
  }

  async function handleCreateMcp(e: React.FormEvent) {
    e.preventDefault();
    if (!mcpName.trim() || !mcpUrl.trim()) return;
    setError(null);
    setCreatingMcp(true);
    try {
      await athenaApi.createMCPServer(token, {
        name: mcpName.trim(),
        transport: mcpTransport,
        endpoint_url: mcpUrl.trim(),
      });
      setMcpName("");
      setMcpUrl("");
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "注册 MCP Server 失败");
    } finally {
      setCreatingMcp(false);
    }
  }

  return (
    <div className="animate-reveal mx-auto max-w-7xl space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-2 border-b border-white/[0.07] pb-4">
        <div>
          <div className="font-mono-tech text-[10px] tracking-[0.2em] text-amber-400/90">
            ASSET FOUNDRY // SKILLS · RAG · MCP
          </div>
          <h2 className="font-display mt-1 text-3xl text-white">
            资产中心（Skills / RAG 知识库 / MCP）
          </h2>
          <p className="mt-1 text-xs text-zinc-400">
            在此创建的技能、知识库与远程 MCP 工具，均可在 Agent 编排工作台直接勾选挂载
          </p>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
          {error}
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-3">
        {/* Column 1: Skills */}
        <div className="panel-surface flex flex-col space-y-4 rounded-xl p-5">
          <div className="flex items-center justify-between">
            <h3 className="font-mono-tech text-xs font-semibold tracking-wider text-teal-300 uppercase">
              01 // SKILLS ({skills.length})
            </h3>
          </div>
          <form
            onSubmit={handleCreateSkill}
            className="space-y-2.5 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-3"
          >
            <input
              value={skillName}
              onChange={(e) => {
                setSkillName(e.target.value);
                if (!slugTouched) setSkillSlug(toValidSlug(e.target.value));
              }}
              placeholder="Skill 名称，如：SQL 慢查询诊断"
              required
              className="well-surface w-full rounded px-2.5 py-1.5 text-xs text-white"
            />
            <input
              value={skillSlug}
              onChange={(e) => {
                setSlugTouched(true);
                setSkillSlug(e.target.value);
              }}
              placeholder="英文 Slug，如 sql-diagnostics"
              required
              className="well-surface font-mono-tech w-full rounded px-2.5 py-1.5 text-xs text-white"
            />
            <input
              value={skillDesc}
              onChange={(e) => setSkillDesc(e.target.value)}
              placeholder="简短描述（供 Agent 决定何时加载）"
              required
              className="well-surface w-full rounded px-2.5 py-1.5 text-xs text-white"
            />
            <textarea
              value={skillMd}
              onChange={(e) => setSkillMd(e.target.value)}
              rows={3}
              placeholder="Markdown 完整技能指令"
              required
              className="well-surface font-mono-tech w-full rounded p-2 text-xs text-white"
            />
            <button
              type="submit"
              disabled={creatingSkill}
              className="btn-gold w-full rounded-lg py-1.5 text-xs"
            >
              {creatingSkill ? "创建中..." : "+ 新建 Skill"}
            </button>
          </form>

          <div className="space-y-2">
            {skills.length === 0 ? (
              <p className="text-xs text-zinc-500">暂无 Skill</p>
            ) : (
              skills.map((s) => (
                <div
                  key={s.id}
                  className="rounded-lg border border-white/[0.07] bg-[#131317] p-3 text-xs"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="font-medium text-white">{s.name}</div>
                      <div className="font-mono-tech text-[10px] text-teal-300">
                        {s.slug} · v{s.version}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={async () => {
                        await athenaApi.deleteSkill(token, s.id);
                        await onRefresh();
                      }}
                      className="text-[11px] text-rose-400 hover:text-rose-300"
                    >
                      删除
                    </button>
                  </div>
                  <p className="mt-1 text-[11px] text-zinc-400">{s.description}</p>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Column 2: Knowledge Bases */}
        <div className="panel-surface flex flex-col space-y-4 rounded-xl p-5">
          <h3 className="font-mono-tech text-xs font-semibold tracking-wider text-sky-300 uppercase">
            02 // KNOWLEDGE RAG ({knowledgeBases.length})
          </h3>
          <form
            onSubmit={handleCreateKb}
            className="space-y-2.5 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-3"
          >
            <input
              value={kbName}
              onChange={(e) => setKbName(e.target.value)}
              placeholder="知识库名称，如：产品售后手册"
              required
              className="well-surface w-full rounded px-2.5 py-1.5 text-xs text-white"
            />
            <div className="flex gap-2">
              <input
                value={kbDesc}
                onChange={(e) => setKbDesc(e.target.value)}
                placeholder="描述（可选）"
                className="well-surface flex-1 rounded px-2.5 py-1.5 text-xs text-white"
              />
              <input
                type="number"
                min={64}
                max={4096}
                value={kbChunkSize}
                onChange={(e) => setKbChunkSize(Number(e.target.value) || 512)}
                title="Chunk Size"
                className="well-surface font-mono-tech w-20 rounded px-2 py-1.5 text-xs text-white"
              />
            </div>
            <button
              type="submit"
              disabled={creatingKb}
              className="btn-gold w-full rounded-lg py-1.5 text-xs"
            >
              {creatingKb ? "创建中..." : "+ 新建知识库"}
            </button>
          </form>

          {knowledgeBases.length > 0 && (
            <div className="space-y-2 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-3">
              <label className="block text-[11px] text-zinc-400">选择知识库写入文档：</label>
              <select
                value={selectedKbId}
                onChange={(e) => setSelectedKbId(e.target.value)}
                className="well-surface w-full rounded px-2.5 py-1.5 text-xs text-white"
              >
                {knowledgeBases.map((kb) => (
                  <option key={kb.id} value={kb.id}>
                    {kb.name} (chunk={kb.chunk_size})
                  </option>
                ))}
              </select>
              <form onSubmit={handleIngestDoc} className="space-y-2">
                <input
                  value={docFilename}
                  onChange={(e) => setDocFilename(e.target.value)}
                  placeholder="文档名称，如 faq.md"
                  required
                  className="well-surface font-mono-tech w-full rounded px-2.5 py-1.5 text-xs text-white"
                />
                <textarea
                  value={docContent}
                  onChange={(e) => setDocContent(e.target.value)}
                  rows={3}
                  placeholder="粘贴文本或 Markdown 内容进行切片索引..."
                  required
                  className="well-surface w-full rounded p-2 text-xs text-white"
                />
                <button
                  type="submit"
                  disabled={ingestingDoc}
                  className="w-full rounded-lg border border-sky-400/40 bg-sky-400/15 py-1.5 text-xs font-medium text-sky-200 hover:bg-sky-400/25 disabled:opacity-50"
                >
                  {ingestingDoc ? "索引中..." : "导入文本到当前知识库"}
                </button>
              </form>
              {kbDocs.length > 0 && (
                <div className="space-y-1 pt-1">
                  <div className="font-mono-tech text-[10px] text-zinc-400">
                    DOCUMENTS ({kbDocs.length})
                  </div>
                  {kbDocs.map((d) => (
                    <div
                      key={d.id}
                      className="flex items-center justify-between rounded border border-white/[0.07] bg-[#131317] px-2 py-1 text-[11px]"
                    >
                      <span className="truncate text-zinc-200">{d.filename}</span>
                      <span className="font-mono-tech shrink-0 text-[10px] text-zinc-400">
                        {d.status} · {d.chunk_count} chunks
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Column 3: MCP Servers */}
        <div className="panel-surface flex flex-col space-y-4 rounded-xl p-5">
          <h3 className="font-mono-tech text-xs font-semibold tracking-wider text-amber-300 uppercase">
            03 // REMOTE MCP ({mcpServers.length})
          </h3>
          <form
            onSubmit={handleCreateMcp}
            className="space-y-2.5 rounded-xl border border-white/[0.07] bg-[#0b0b0e] p-3"
          >
            <input
              value={mcpName}
              onChange={(e) => setMcpName(e.target.value)}
              placeholder="MCP 名称，如：Order Service MCP"
              required
              className="well-surface w-full rounded px-2.5 py-1.5 text-xs text-white"
            />
            <select
              value={mcpTransport}
              onChange={(e) =>
                setMcpTransport(e.target.value as "streamable_http" | "sse")
              }
              className="well-surface w-full rounded px-2.5 py-1.5 text-xs text-white"
            >
              <option value="streamable_http">streamable_http</option>
              <option value="sse">sse</option>
            </select>
            <input
              value={mcpUrl}
              onChange={(e) => setMcpUrl(e.target.value)}
              placeholder="https://mcp.example.com/mcp"
              required
              className="well-surface font-mono-tech w-full rounded px-2.5 py-1.5 text-xs text-white"
            />
            <button
              type="submit"
              disabled={creatingMcp}
              className="btn-gold w-full rounded-lg py-1.5 text-xs"
            >
              {creatingMcp ? "注册中..." : "+ 注册 MCP Server"}
            </button>
          </form>

          <div className="space-y-2">
            {mcpServers.length === 0 ? (
              <p className="text-xs text-zinc-500">暂无 MCP Server</p>
            ) : (
              mcpServers.map((m) => (
                <div
                  key={m.id}
                  className="rounded-lg border border-white/[0.07] bg-[#131317] p-3 text-xs"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="truncate font-medium text-white">{m.name}</div>
                      <div className="font-mono-tech truncate text-[10px] text-zinc-400">
                        {m.endpoint_url}
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      <button
                        type="button"
                        disabled={syncingId === m.id}
                        onClick={async () => {
                          setSyncingId(m.id);
                          setError(null);
                          try {
                            await athenaApi.syncMCPServer(token, m.id);
                            await onRefresh();
                          } catch (err) {
                            setError(err instanceof Error ? err.message : "同步失败");
                          } finally {
                            setSyncingId(null);
                          }
                        }}
                        className="text-[11px] text-amber-300 hover:text-amber-200"
                      >
                        {syncingId === m.id ? "同步中" : "Sync"}
                      </button>
                      <button
                        type="button"
                        onClick={async () => {
                          await athenaApi.deleteMCPServer(token, m.id);
                          await onRefresh();
                        }}
                        className="text-[11px] text-rose-400 hover:text-rose-300"
                      >
                        删除
                      </button>
                    </div>
                  </div>
                  <div className="font-mono-tech mt-2 text-[10px] text-zinc-400">
                    {m.cached_tools.length} CACHED TOOLS
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
