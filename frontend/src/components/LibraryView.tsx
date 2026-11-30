"use client";

import { useEffect, useState, useCallback } from "react";
import {
  Award,
  BookOpen,
  Bookmark,
  BookmarkCheck,
  CloudDownload,
  Loader2,
  Search,
} from "lucide-react";
import {
  EVIDENCE_LABEL_MAP,
  JOURNAL_TIER_LABEL,
  type PubMedArticle,
} from "@/lib/types";
import { fetchArticles, ingestMultiSource } from "@/lib/api";

const PUBLIC_SOURCES = [
  { id: "pubmed", label: "PubMed" },
  { id: "europepmc", label: "Europe PMC" },
  { id: "openalex", label: "OpenAlex" },
  { id: "clinicaltrials", label: "ClinicalTrials.gov" },
  { id: "medrxiv", label: "medRxiv" },
];

interface LibraryViewProps {
  bookmarkedPmids: Set<string>;
  onSelectArticle: (article: PubMedArticle) => void;
  onToggleBookmark: (article: PubMedArticle) => void;
  onCorpusChanged: () => void;
}

export function LibraryView({
  bookmarkedPmids,
  onSelectArticle,
  onToggleBookmark,
  onCorpusChanged,
}: LibraryViewProps) {
  const [articles, setArticles] = useState<PubMedArticle[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [evidenceLevel, setEvidenceLevel] = useState<string>("");
  const [keyword, setKeyword] = useState("");
  const [ingestTerm, setIngestTerm] = useState("");
  const [selectedSources, setSelectedSources] = useState<string[]>([
    "pubmed",
    "europepmc",
    "openalex",
    "clinicaltrials",
  ]);
  const [ingesting, setIngesting] = useState(false);
  const [ingestNotice, setIngestNotice] = useState("");

  const toggleSource = (id: string) => {
    setSelectedSources((prev) =>
      prev.includes(id) ? prev.filter((s) => s !== id) : [...prev, id]
    );
  };

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetchArticles({
        evidence_level: evidenceLevel || undefined,
        q: keyword || undefined,
        limit: 40,
      });
      setArticles(res.items);
      setTotal(res.total);
    } finally {
      setLoading(false);
    }
  }, [evidenceLevel, keyword]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleIngest = async () => {
    const term = ingestTerm.trim();
    if (!term || ingesting || selectedSources.length === 0) return;
    setIngesting(true);
    setIngestNotice("");
    try {
      const res = await ingestMultiSource({
        query: term,
        sources: selectedSources,
        per_source_limit: 12,
      });
      const detail = Object.entries(res.per_source_fetched)
        .map(([k, v]) => `${k}:${v}`)
        .join(" · ");
      setIngestNotice(
        `多源汇聚去重入库 ${res.deduped_ingested} 篇（${detail}），当前总库 ${res.corpus_size} 篇`
      );
      setIngestTerm("");
      onCorpusChanged();
      await load();
    } catch (err) {
      setIngestNotice(`抓取失败：${String(err)}`);
    } finally {
      setIngesting(false);
    }
  };

  return (
    <div className="flex h-screen min-w-0 flex-1 flex-col bg-scira-bg dark:bg-scira-darkBg">
      <header className="flex h-12 items-center justify-between border-b border-scira-border/70 bg-scira-bg px-6 dark:border-scira-darkBorder dark:bg-scira-darkBg">
        <div className="flex items-center gap-2">
          <BookOpen className="h-4 w-4 text-scira-espresso dark:text-amber-300" />
          <h1 className="text-sm font-medium text-scira-ink dark:text-white">
            指南与循证文献库
          </h1>
          <span className="rounded-full bg-scira-sidebar px-2 py-0.5 font-mono text-[11px] text-scira-muted dark:bg-white/[0.08] dark:text-stone-300">
            {total} 篇
          </span>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto px-6 py-5">
        <div className="mx-auto max-w-5xl space-y-4">
          <div className="rounded-2xl border border-scira-border bg-white p-3.5 shadow-[0_1px_4px_rgba(0,0,0,0.03)] dark:border-scira-darkBorder dark:bg-scira-darkCard">
            <div className="flex flex-wrap items-center gap-2">
              <CloudDownload className="h-4 w-4 text-scira-espresso dark:text-amber-300" />
              <span className="text-xs font-medium text-scira-ink dark:text-white">
                实时扩展本地库：
              </span>
              <input
                value={ingestTerm}
                onChange={(e) => setIngestTerm(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && void handleIngest()}
                placeholder="输入英文检索式，如: septic shock corticosteroid OR ischemic stroke thrombolysis"
                className="min-w-[240px] flex-1 rounded-full border border-scira-border bg-scira-bg px-3.5 py-1.5 text-xs text-scira-ink focus:border-[#CFCBC4] focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
              />
              <button
                onClick={() => void handleIngest()}
                disabled={ingesting || !ingestTerm.trim() || selectedSources.length === 0}
                className="inline-flex items-center gap-1.5 rounded-full bg-scira-espresso px-4 py-1.5 text-xs font-medium text-white transition hover:bg-scira-espressoHover disabled:opacity-50"
              >
                {ingesting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                多源并发抓取入库
              </button>
            </div>
            <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] text-scira-muted">数据源：</span>
              {PUBLIC_SOURCES.map((src) => {
                const active = selectedSources.includes(src.id);
                return (
                  <button
                    key={src.id}
                    type="button"
                    onClick={() => toggleSource(src.id)}
                    className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium transition ${
                      active
                        ? "bg-scira-ink text-white dark:bg-white dark:text-scira-ink"
                        : "bg-scira-sidebar text-scira-muted hover:text-scira-ink dark:bg-white/[0.06] dark:text-stone-400"
                    }`}
                  >
                    {src.label}
                  </button>
                );
              })}
            </div>
            {ingestNotice && (
              <p className="mt-2 text-xs text-scira-espresso dark:text-amber-300">{ingestNotice}</p>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-1.5">
              {[
                { key: "", label: "全部" },
                { key: "guideline", label: "临床指南" },
                { key: "meta_analysis", label: "Meta / 系统评价" },
                { key: "rct", label: "RCT" },
                { key: "observational", label: "队列 / 观察" },
              ].map((tab) => (
                <button
                  key={tab.key}
                  onClick={() => setEvidenceLevel(tab.key)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                    evidenceLevel === tab.key
                      ? "bg-slate-900 text-white dark:bg-cyan-500/20 dark:text-cyan-300 dark:ring-1 dark:ring-cyan-400/40"
                      : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-slate-50 dark:bg-obsidian-900 dark:text-slate-400 dark:ring-white/10 dark:hover:text-white"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <div className="relative w-64">
              <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
              <input
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                placeholder="筛选标题、期刊或 PMID..."
                className="w-full rounded-lg border border-slate-200 bg-white py-1.5 pl-8 pr-3 text-xs text-slate-800 focus:border-cyan-500 focus:outline-none dark:border-white/10 dark:bg-obsidian-900 dark:text-slate-100"
              />
            </div>
          </div>

          {loading ? (
            <div className="flex items-center justify-center py-16 text-xs text-slate-400">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              加载文献库中...
            </div>
          ) : articles.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-300 bg-white py-14 text-center text-xs text-slate-400 dark:border-white/10 dark:bg-obsidian-900/60">
              当前筛选条件下暂无文献，可在上方输入关键词实时抓取 PubMed 入库。
            </div>
          ) : (
            <div className="space-y-2.5">
              {articles.map((art) => {
                const ev = EVIDENCE_LABEL_MAP[art.evidence_level] || EVIDENCE_LABEL_MAP.other;
                const tier = JOURNAL_TIER_LABEL[art.journal_tier];
                const saved = bookmarkedPmids.has(art.pmid);
                return (
                  <div
                    key={art.pmid}
                    onClick={() => onSelectArticle(art)}
                    className="cursor-pointer rounded-xl border border-slate-200/90 bg-white/95 p-4 transition hover:border-cyan-500/50 hover:shadow-glow dark:border-white/[0.08] dark:bg-obsidian-900/90 dark:hover:border-cyan-400/40"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
                          <span
                            className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${ev.badge} dark:border-cyan-500/30 dark:bg-cyan-500/10 dark:text-cyan-300`}
                          >
                            {ev.label}
                          </span>
                          {tier && (
                            <span className="inline-flex items-center gap-0.5 rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[10px] font-medium text-amber-800 dark:border-amber-400/30 dark:bg-amber-500/15 dark:text-amber-300">
                              <Award className="h-2.5 w-2.5" />
                              {tier}
                            </span>
                          )}
                          <span className="text-[11px] font-medium text-cyan-700 dark:text-cyan-400">
                            {art.journal_iso || art.journal}
                          </span>
                          <span className="font-mono text-[11px] text-slate-400">
                            · {art.pub_year || "-"} · PMID: {art.pmid}
                          </span>
                        </div>
                        <h3 className="text-sm font-semibold leading-snug text-slate-900 dark:text-white">
                          {art.title}
                        </h3>
                        {art.abstract && (
                          <p className="mt-1.5 line-clamp-2 text-xs leading-relaxed text-slate-500 dark:text-slate-400">
                            {art.abstract.replace(
                              /<\/?(?:p|i|b|u|em|strong|sup|sub|br)\s*\/?>/gi,
                              ""
                            )}
                          </p>
                        )}
                      </div>
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          onToggleBookmark(art);
                        }}
                        title={saved ? "取消收藏" : "收藏到个人空间"}
                        className={`rounded-lg border p-1.5 transition ${
                          saved
                            ? "border-cyan-500/40 bg-cyan-500/15 text-cyan-600 dark:text-cyan-300"
                            : "border-slate-200 text-slate-400 hover:text-cyan-500 dark:border-white/10"
                        }`}
                      >
                        {saved ? (
                          <BookmarkCheck className="h-4 w-4" />
                        ) : (
                          <Bookmark className="h-4 w-4" />
                        )}
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
