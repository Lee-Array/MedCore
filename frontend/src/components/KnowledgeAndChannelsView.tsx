"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Bot,
  Check,
  Copy,
  FileText,
  Loader2,
  Send,
  Shield,
  Trash2,
  Upload,
} from "lucide-react";
import type { BotResponse, KnowledgeDocRecord } from "@/lib/types";
import {
  API_BASE,
  askMedCoreBot,
  deleteKnowledgeDoc,
  fetchKnowledgeDocs,
  ingestKnowledgeDoc,
} from "@/lib/api";

export function KnowledgeAndChannelsView() {
  const [docs, setDocs] = useState<KnowledgeDocRecord[]>([]);
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [scope, setScope] = useState<"user" | "team">("team");
  const [filename, setFilename] = useState("");
  const [contentBase64, setContentBase64] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState("");

  const [botInput, setBotInput] = useState("@MedCore 脓毒性休克 血压 80/50 去甲肾上腺素一线用法");
  const [botLoading, setBotLoading] = useState(false);
  const [botReply, setBotReply] = useState<BotResponse | null>(null);
  const [copiedMcp, setCopiedMcp] = useState(false);

  const loadDocs = useCallback(async () => {
    const list = await fetchKnowledgeDocs().catch(() => []);
    setDocs(list);
  }, []);

  useEffect(() => {
    void loadDocs();
  }, [loadDocs]);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setFilename(file.name);
    if (!title.trim()) {
      setTitle(file.name.replace(/\.[^.]+$/, ""));
    }
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      const idx = result.indexOf(",");
      setContentBase64(idx >= 0 ? result.slice(idx + 1) : result);
    };
    reader.readAsDataURL(file);
  };

  const handleIngest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || (!content.trim() && !contentBase64)) return;
    setUploading(true);
    setUploadError("");
    try {
      const doc = await ingestKnowledgeDoc({
        title: title.trim(),
        content: content.trim(),
        filename,
        content_base64: contentBase64,
        scope,
      });
      setDocs((prev) => [doc, ...prev]);
      setTitle("");
      setContent("");
      setFilename("");
      setContentBase64("");
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "上传失败");
    } finally {
      setUploading(false);
    }
  };

  const handleDelete = async (docId: string) => {
    await deleteKnowledgeDoc(docId);
    setDocs((prev) => prev.filter((d) => d.id !== docId));
  };

  const handleBotTest = async () => {
    if (!botInput.trim() || botLoading) return;
    setBotLoading(true);
    try {
      const res = await askMedCoreBot(botInput.trim());
      setBotReply(res);
    } finally {
      setBotLoading(false);
    }
  };

  const mcpSnippet = JSON.stringify(
    {
      mcpServers: {
        medcore: {
          url: `${API_BASE}/mcp`,
        },
      },
    },
    null,
    2
  );

  const handleCopyMcp = () => {
    void navigator.clipboard.writeText(mcpSnippet);
    setCopiedMcp(true);
    setTimeout(() => setCopiedMcp(false), 1800);
  };

  return (
    <div className="flex h-screen min-w-0 flex-1 flex-col overflow-y-auto bg-scira-bg px-6 py-6 dark:bg-scira-darkBg">
      <div className="mx-auto w-full max-w-4xl space-y-6">
        <div>
          <h1 className="text-xl font-medium tracking-tight text-scira-ink dark:text-white">
            私有指南知识库 & Grok Bot / MCP 接入
          </h1>
          <p className="mt-1 text-xs text-scira-muted dark:text-stone-400">
            上传科室中文指南、院内 SOP 参与 Chunk RAG 联合出证；同时支持飞书 / Telegram Bot 群聊 `@MedCore` 与反向 MCP Server 接入。
          </p>
        </div>

        {/* PII Protection Notice */}
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50/70 px-3.5 py-2.5 text-xs text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300">
          <Shield className="h-4 w-4 shrink-0" />
          <span>
            已默认开启 <strong>病历 PII/PHI 前置脱敏 Hook</strong>：提问中的患者姓名、手机号、身份证号、住院/病历号会在发往外部大模型前自动脱敏。
          </span>
        </div>

        {/* Private & Department Guideline Chunk RAG Upload */}
        <form
          onSubmit={(e) => void handleIngest(e)}
          className="rounded-2xl border border-scira-border bg-white p-4 shadow-[0_1px_4px_rgba(0,0,0,0.03)] dark:border-scira-darkBorder dark:bg-scira-darkCard"
        >
          <div className="mb-3 flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-xs font-medium text-scira-ink dark:text-white">
              <Upload className="h-3.5 w-3.5 text-scira-muted" />
              上传私有/科室指南或院内 SOP（支持 .md / .txt / .pdf 或直接粘贴）
            </span>
            <select
              value={scope}
              onChange={(e) => setScope(e.target.value as "user" | "team")}
              className="rounded-full border border-scira-border bg-scira-bg px-3 py-1 text-xs text-scira-ink dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
            >
              <option value="team">科室共享（全员检索）</option>
              <option value="user">个人私有（仅自己可见）</option>
            </select>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="文档标题，如：本科室脓毒症集束化治疗 SOP (2026版)"
              className="rounded-xl border border-scira-border bg-scira-bg px-3 py-2 text-xs text-scira-ink focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
            />
            <label className="flex cursor-pointer items-center justify-between rounded-xl border border-dashed border-scira-border bg-scira-bg px-3 py-2 text-xs text-scira-muted hover:border-scira-ink dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-stone-400">
              <span className="truncate">{filename || "选择本地 .md / .txt / .pdf 文件（可选）"}</span>
              <input
                type="file"
                accept=".md,.txt,.pdf"
                onChange={handleFileChange}
                className="hidden"
              />
            </label>
          </div>

          <textarea
            rows={4}
            value={content}
            onChange={(e) => setContent(e.target.value)}
            placeholder="或者直接粘贴指南条款 / 科室诊疗常规正文，系统会自动按章节分块并加入问答检索..."
            className="mt-3 w-full rounded-xl border border-scira-border bg-scira-bg p-3 text-xs text-scira-ink focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
          />

          {uploadError && <div className="mt-2 text-xs text-red-600">{uploadError}</div>}

          <div className="mt-3 flex justify-end">
            <button
              type="submit"
              disabled={uploading || !title.trim() || (!content.trim() && !contentBase64)}
              className="inline-flex items-center gap-1.5 rounded-full bg-scira-espresso px-4 py-1.5 text-xs font-medium text-white hover:bg-scira-espressoHover disabled:opacity-40"
            >
              {uploading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
              切分并入库
            </button>
          </div>
        </form>

        {/* Uploaded Docs List */}
        <div className="space-y-2">
          {docs.map((doc) => (
            <div
              key={doc.id}
              className="flex items-center justify-between rounded-xl border border-scira-border bg-white px-4 py-3 text-xs dark:border-scira-darkBorder dark:bg-scira-darkCard"
            >
              <div className="flex items-center gap-2.5">
                <FileText className="h-4 w-4 text-scira-muted" />
                <div>
                  <div className="flex items-center gap-2 font-medium text-scira-ink dark:text-white">
                    <span>{doc.title}</span>
                    <span className="rounded-full bg-scira-sidebar px-2 py-0.5 text-[10px] text-scira-muted dark:bg-white/10">
                      {doc.scope === "team" ? "科室共享" : "个人私有"}
                    </span>
                  </div>
                  <div className="mt-0.5 text-[11px] text-scira-muted">
                    {doc.chunk_count} 个检索切片 · {doc.char_count} 字 · {new Date(doc.created_at).toLocaleString()}
                  </div>
                </div>
              </div>
              <button
                onClick={() => void handleDelete(doc.id)}
                className="rounded-lg p-1.5 text-scira-muted hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-500/10"
                title="删除文档"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>

        {/* Grok Bot Simulator & IM Webhooks */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="rounded-2xl border border-scira-border bg-white p-4 shadow-[0_1px_3px_rgba(0,0,0,0.03)] dark:border-scira-darkBorder dark:bg-scira-darkCard">
            <div className="mb-2 flex items-center gap-1.5 text-xs font-medium text-scira-ink dark:text-white">
              <Bot className="h-4 w-4 text-scira-amberText" />
              Grok Bot 群聊 `@MedCore` 实时模拟台
            </div>
            <div className="flex gap-2">
              <input
                value={botInput}
                onChange={(e) => setBotInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") void handleBotTest();
                }}
                className="min-w-0 flex-1 rounded-xl border border-scira-border bg-scira-bg px-3 py-2 text-xs text-scira-ink focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
              />
              <button
                onClick={() => void handleBotTest()}
                disabled={botLoading}
                className="inline-flex items-center gap-1 rounded-xl bg-scira-espresso px-3 py-2 text-xs font-medium text-white hover:bg-scira-espressoHover disabled:opacity-40"
              >
                {botLoading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
                测试
              </button>
            </div>
            {botReply && (
              <pre className="mt-3 max-h-64 overflow-y-auto whitespace-pre-wrap rounded-xl border border-scira-border/70 bg-scira-bg p-3 font-sans text-xs leading-relaxed text-scira-ink dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-stone-200">
                {botReply.card_markdown}
              </pre>
            )}
            <div className="mt-3 space-y-1 text-[11px] text-scira-muted">
              <div>飞书 Webhook：<code className="font-mono">{API_BASE}/v1/channels/feishu/webhook</code></div>
              <div>Telegram Webhook：<code className="font-mono">{API_BASE}/v1/channels/telegram/webhook</code></div>
              <div>通用 Bot API：<code className="font-mono">{API_BASE}/v1/channels/bot/ask</code></div>
            </div>
          </div>

          <div className="rounded-2xl border border-scira-border bg-white p-4 shadow-[0_1px_3px_rgba(0,0,0,0.03)] dark:border-scira-darkBorder dark:bg-scira-darkCard">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-medium text-scira-ink dark:text-white">
                反向暴露为标准 MCP Server（供 Claude Code / Cursor / Antigravity 调用）
              </span>
              <button
                onClick={handleCopyMcp}
                className="inline-flex items-center gap-1 rounded-full border border-scira-border px-2.5 py-1 text-[11px] text-scira-muted hover:text-scira-ink dark:border-scira-darkBorder dark:text-stone-300"
              >
                {copiedMcp ? <Check className="h-3 w-3 text-emerald-600" /> : <Copy className="h-3 w-3" />}
                {copiedMcp ? "已复制" : "复制配置"}
              </button>
            </div>
            <pre className="overflow-x-auto rounded-xl border border-scira-border/70 bg-scira-bg p-3 font-mono text-[11px] text-scira-ink dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-stone-200">
              {mcpSnippet}
            </pre>
            <p className="mt-2.5 text-[11px] text-scira-muted dark:text-stone-400">
              对外暴露 3 个医学工具：<code className="font-mono">medcore_search_evidence</code>、<code className="font-mono">medcore_clinical_calc</code>、<code className="font-mono">medcore_search_local_knowledge</code>。
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
