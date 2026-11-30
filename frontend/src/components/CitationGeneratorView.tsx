"use client";

import { useState } from "react";
import { Check, Copy, Loader2, Quote } from "lucide-react";
import { formatCitations } from "@/lib/api";

const STYLES = [
  { id: "vancouver", label: "Vancouver (NEJM / Lancet / PubMed)" },
  { id: "gbt7714", label: "GB/T 7714 (中华医学会 / 国内期刊)" },
  { id: "ama", label: "AMA (JAMA 标准)" },
  { id: "apa", label: "APA 7th" },
  { id: "bibtex", label: "BibTeX (.bib)" },
  { id: "ris", label: "EndNote / Zotero (.ris)" },
];

export function CitationGeneratorView() {
  const [mode, setMode] = useState<"ids" | "query">("ids");
  const [idsInput, setIdsInput] = useState("35271808\n38032683");
  const [queryInput, setQueryInput] = useState("2022年后脓毒症休克去甲肾上腺素最新RCT");
  const [style, setStyle] = useState("vancouver");
  const [loading, setLoading] = useState(false);
  const [resultText, setResultText] = useState("");
  const [items, setItems] = useState<
    { pmid: string; doi: string; title: string; source: string; formatted: string }[]
  >([]);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");

  const handleGenerate = async () => {
    setLoading(true);
    setError("");
    try {
      const identifiers =
        mode === "ids"
          ? idsInput
              .split(/[\n,;，；\s]+/)
              .map((s) => s.trim())
              .filter(Boolean)
          : [];
      const res = await formatCitations({
        identifiers,
        query: mode === "query" ? queryInput.trim() : "",
        style,
        limit: 8,
      });
      setItems(res.items);
      setResultText(res.combined_text);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const handleCopyAll = async () => {
    if (!resultText) return;
    await navigator.clipboard.writeText(resultText);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="flex h-screen min-w-0 flex-1 flex-col bg-scira-bg dark:bg-scira-darkBg">
      <header className="flex h-12 items-center justify-between border-b border-scira-border/70 px-6 dark:border-scira-darkBorder">
        <div className="flex items-center gap-2">
          <Quote className="h-4 w-4 text-scira-espresso dark:text-amber-300" />
          <h1 className="text-sm font-medium text-scira-ink dark:text-white">
            医学引文生成器 · Citation Generator
          </h1>
          <span className="hidden rounded-full bg-scira-amberBg px-2.5 py-0.5 text-[11px] font-medium text-scira-amberText dark:bg-amber-500/20 dark:text-amber-300 sm:inline">
            真实 PubMed / Europe PMC 溯源 · 零编造
          </span>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-4xl space-y-5">
          {/* Input Panel */}
          <div className="rounded-2xl border border-scira-border bg-white p-5 shadow-[0_1px_4px_rgba(0,0,0,0.03)] dark:border-scira-darkBorder dark:bg-scira-darkCard">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <div className="inline-flex rounded-full bg-scira-sidebar p-1 text-xs font-medium dark:bg-white/[0.06]">
                <button
                  onClick={() => setMode("ids")}
                  className={`rounded-full px-3.5 py-1 transition ${
                    mode === "ids"
                      ? "bg-white text-scira-ink shadow-sm dark:bg-scira-darkBg dark:text-white"
                      : "text-scira-muted dark:text-stone-400"
                  }`}
                >
                  按 PMID / DOI 批量生成
                </button>
                <button
                  onClick={() => setMode("query")}
                  className={`rounded-full px-3.5 py-1 transition ${
                    mode === "query"
                      ? "bg-white text-scira-ink shadow-sm dark:bg-scira-darkBg dark:text-white"
                      : "text-scira-muted dark:text-stone-400"
                  }`}
                >
                  按临床主题自动匹配文献
                </button>
              </div>

              <select
                value={style}
                onChange={(e) => setStyle(e.target.value)}
                className="rounded-full border border-scira-border bg-scira-bg px-3.5 py-1.5 text-xs font-medium text-scira-ink focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
              >
                {STYLES.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.label}
                  </option>
                ))}
              </select>
            </div>

            {mode === "ids" ? (
              <textarea
                rows={4}
                value={idsInput}
                onChange={(e) => setIdsInput(e.target.value)}
                placeholder="每行输入一个 PMID 或 DOI（如 35271808 或 10.1056/NEJMoa...），未在本地库中会自动从 PubMed / Europe PMC 实时解析..."
                className="w-full rounded-xl border border-scira-border bg-scira-bg p-3 font-mono text-xs text-scira-ink focus:border-scira-espresso focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
              />
            ) : (
              <input
                value={queryInput}
                onChange={(e) => setQueryInput(e.target.value)}
                placeholder="输入临床主题（中文/英文皆可），系统自动检索高证据文献并输出标准参考文献..."
                className="w-full rounded-xl border border-scira-border bg-scira-bg px-3.5 py-2.5 text-sm text-scira-ink focus:border-scira-espresso focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
              />
            )}

            <div className="mt-3 flex items-center justify-between">
              <span className="text-[11px] text-scira-muted dark:text-stone-400">
                支持 Vancouver / GB/T 7714 / AMA / APA / BibTeX / EndNote RIS
              </span>
              <button
                onClick={() => void handleGenerate()}
                disabled={loading}
                className="inline-flex items-center gap-1.5 rounded-full bg-scira-espresso px-5 py-2 text-xs font-medium text-white transition hover:bg-scira-espressoHover disabled:opacity-50"
              >
                {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                生成标准引文
              </button>
            </div>
            {error && <p className="mt-2 text-xs text-red-600">{error}</p>}
          </div>

          {/* Output Panel */}
          {items.length > 0 && (
            <div className="rounded-2xl border border-scira-border bg-white p-5 shadow-[0_1px_4px_rgba(0,0,0,0.03)] dark:border-scira-darkBorder dark:bg-scira-darkCard">
              <div className="mb-3 flex items-center justify-between">
                <span className="text-xs font-semibold text-scira-ink dark:text-white">
                  已生成 {items.length} 条可核验参考文献（{style.toUpperCase()}）
                </span>
                <button
                  onClick={() => void handleCopyAll()}
                  className="inline-flex items-center gap-1.5 rounded-full border border-scira-border bg-scira-bg px-3 py-1 text-xs font-medium text-scira-ink transition hover:bg-scira-sidebar dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
                >
                  {copied ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-600" />
                      已复制全部
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" />
                      一键复制全部
                    </>
                  )}
                </button>
              </div>
              <pre className="whitespace-pre-wrap rounded-xl border border-scira-border/80 bg-scira-bg p-4 font-mono text-xs leading-relaxed text-scira-ink dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-stone-200">
                {resultText}
              </pre>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
