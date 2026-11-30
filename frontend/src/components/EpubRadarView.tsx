"use client";

import { useEffect, useState, useCallback } from "react";
import { Award, Loader2, Newspaper, RefreshCw } from "lucide-react";
import {
  EVIDENCE_LABEL_MAP,
  JOURNAL_TIER_LABEL,
  type PubMedArticle,
} from "@/lib/types";
import { fetchArticles, syncEpub } from "@/lib/api";

interface EpubRadarViewProps {
  onSelectArticle: (article: PubMedArticle) => void;
  onCorpusChanged: () => void;
}

export function EpubRadarView({ onSelectArticle, onCorpusChanged }: EpubRadarViewProps) {
  const [articles, setArticles] = useState<PubMedArticle[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [topic, setTopic] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetchArticles({ source: "epub_ahead", limit: 40 });
      setArticles(res.items);
      setTotal(res.total);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleSync = async () => {
    setSyncing(true);
    setNotice("");
    try {
      const res = await syncEpub(topic, 20);
      setNotice(`已同步 ${res.ingested_count} 篇最新顶刊 Epub Ahead of Print 文献`);
      onCorpusChanged();
      await load();
    } catch (err) {
      setNotice(`同步失败：${String(err)}`);
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="flex h-screen min-w-0 flex-1 flex-col bg-scira-bg dark:bg-scira-darkBg">
      <header className="flex h-12 items-center justify-between border-b border-scira-border/70 bg-scira-bg px-6 dark:border-scira-darkBorder dark:bg-scira-darkBg">
        <div className="flex items-center gap-2">
          <Newspaper className="h-4 w-4 text-scira-espresso dark:text-amber-300" />
          <h1 className="text-sm font-medium text-scira-ink dark:text-white">
            期刊前沿 · Epub Ahead of Print
          </h1>
          <span className="hidden rounded-full bg-scira-amberBg px-2.5 py-0.5 text-[11px] font-medium text-scira-amberText dark:bg-amber-500/20 dark:text-amber-300 sm:inline">
            NEJM / Lancet / JAMA / BMJ / ICM / CCM
          </span>
        </div>
        <span className="font-mono text-xs text-scira-muted dark:text-stone-400">
          监测 {total} 篇
        </span>
      </header>

      <div className="flex-1 overflow-y-auto px-6 py-5">
        <div className="mx-auto max-w-5xl space-y-4">
          <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-scira-border bg-white p-3.5 shadow-[0_1px_4px_rgba(0,0,0,0.03)] dark:border-scira-darkBorder dark:bg-scira-darkCard">
            <input
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              placeholder="可选专科过滤词（留空同步全部顶刊最新 Epub，如: sepsis OR trauma OR cardiology）"
              className="min-w-[240px] flex-1 rounded-full border border-scira-border bg-scira-bg px-3.5 py-1.5 text-xs text-scira-ink focus:border-[#CFCBC4] focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
            />
            <button
              onClick={() => void handleSync()}
              disabled={syncing}
              className="inline-flex items-center gap-1.5 rounded-full bg-scira-espresso px-4 py-1.5 text-xs font-medium text-white transition hover:bg-scira-espressoHover disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
              {syncing ? "同步顶刊中..." : "立即同步最新 Epub"}
            </button>
          </div>
          {notice && <div className="text-xs text-cyan-600 dark:text-cyan-300">{notice}</div>}

          {loading ? (
            <div className="flex items-center justify-center py-16 text-xs text-slate-400">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              加载前沿文献中...
            </div>
          ) : articles.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-300 bg-white py-14 text-center dark:border-white/10 dark:bg-obsidian-900/60">
              <p className="text-sm font-medium text-slate-700 dark:text-slate-200">
                暂未同步顶刊 Epub Ahead of Print 文献
              </p>
              <p className="mt-1 text-xs text-slate-400">
                点击上方「立即同步最新 Epub」，系统将直接从 PubMed 拉取顶刊最新在线发表文章。
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {articles.map((art) => {
                const ev = EVIDENCE_LABEL_MAP[art.evidence_level] || EVIDENCE_LABEL_MAP.other;
                const tier = JOURNAL_TIER_LABEL[art.journal_tier];
                return (
                  <button
                    key={art.pmid}
                    onClick={() => onSelectArticle(art)}
                    className="flex flex-col rounded-xl border border-slate-200/90 bg-white/95 p-4 text-left transition hover:border-cyan-500/50 hover:shadow-glow dark:border-white/[0.08] dark:bg-obsidian-900/90 dark:hover:border-cyan-400/40"
                  >
                    <div className="mb-2 flex flex-wrap items-center gap-1.5">
                      <span className="rounded-full bg-purple-500/15 px-2 py-0.5 text-[10px] font-medium text-purple-700 dark:text-purple-300">
                        Online First
                      </span>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${ev.badge} dark:border-cyan-500/30 dark:bg-cyan-500/10 dark:text-cyan-300`}
                      >
                        {ev.label}
                      </span>
                      {tier && (
                        <span className="inline-flex items-center gap-0.5 rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] font-medium text-amber-800 dark:text-amber-300">
                          <Award className="h-2.5 w-2.5" />
                          {tier}
                        </span>
                      )}
                    </div>
                    <h3 className="line-clamp-2 text-sm font-semibold leading-snug text-slate-900 dark:text-white">
                      {art.title}
                    </h3>
                    <p className="mt-2 line-clamp-3 flex-1 text-xs leading-relaxed text-slate-500 dark:text-slate-400">
                      {(art.abstract || "点击查看详情与 PubMed 原文").replace(
                        /<\/?(?:p|i|b|u|em|strong|sup|sub|br)\s*\/?>/gi,
                        ""
                      )}
                    </p>
                    <div className="mt-3 flex items-center justify-between border-t border-slate-100 pt-2 text-[11px] text-slate-500 dark:border-white/[0.06]">
                      <span className="truncate font-medium text-cyan-700 dark:text-cyan-400">
                        {art.journal_iso || art.journal}
                      </span>
                      <span className="font-mono text-[10px] text-slate-400">
                        {art.pub_date || art.pub_year} · PMID {art.pmid}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
