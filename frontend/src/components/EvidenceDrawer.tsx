"use client";

import {
  Award,
  Bookmark,
  BookmarkCheck,
  Download,
  ExternalLink,
  FileText,
  X,
} from "lucide-react";
import {
  EVIDENCE_LABEL_MAP,
  JOURNAL_TIER_LABEL,
  type PubMedArticle,
  type ScoreBreakdown,
} from "@/lib/types";

interface EvidenceDrawerProps {
  article: PubMedArticle | null;
  score?: ScoreBreakdown | null;
  citationId?: number | null;
  isBookmarked: boolean;
  onToggleBookmark: (article: PubMedArticle) => void;
  onExportRis: (pmid: string) => void;
  onClose: () => void;
}

export function EvidenceDrawer({
  article,
  score,
  citationId,
  isBookmarked,
  onToggleBookmark,
  onExportRis,
  onClose,
}: EvidenceDrawerProps) {
  if (!article) return null;

  const evMeta = EVIDENCE_LABEL_MAP[article.evidence_level] || EVIDENCE_LABEL_MAP.other;
  const tierLabel = JOURNAL_TIER_LABEL[article.journal_tier];
  const cleanAbstract = article.abstract.replace(
    /<\/?(?:p|i|b|u|em|strong|sup|sub|br)\s*\/?>/gi,
    ""
  );

  return (
    <>
      <div
        onClick={onClose}
        className="fixed inset-0 z-30 bg-black/40 backdrop-blur-[2px] xl:hidden"
      />
      <aside className="fixed right-0 top-0 z-40 flex h-screen w-full max-w-[420px] shrink-0 flex-col border-l border-scira-border bg-white shadow-2xl dark:border-scira-darkBorder dark:bg-scira-darkCard xl:static xl:z-20 xl:w-[420px] xl:shadow-none">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3.5 dark:border-white/[0.06]">
          <div className="flex items-center gap-2">
            {citationId ? (
              <span className="inline-flex h-6 min-w-[24px] items-center justify-center rounded-md bg-cyan-600 px-1.5 font-mono text-xs font-semibold text-white dark:bg-cyan-500/20 dark:text-cyan-300">
                [{citationId}]
              </span>
            ) : (
              <FileText className="h-4 w-4 text-cyan-600 dark:text-cyan-400" />
            )}
            <span className="text-sm font-semibold text-slate-900 dark:text-white">
              循证文献详情
            </span>
            <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-600 dark:bg-white/[0.07] dark:text-cyan-300">
              PMID: {article.pmid}
            </span>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-white/10 dark:hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Scrollable Body */}
        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-4">
          <div className="flex flex-wrap items-center gap-1.5">
            <span
              className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${evMeta.badge} dark:border-cyan-500/30 dark:bg-cyan-500/10 dark:text-cyan-300`}
            >
              {evMeta.label}
            </span>
            {tierLabel && (
              <span className="inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-[11px] font-medium text-amber-800 dark:border-amber-400/30 dark:bg-amber-500/15 dark:text-amber-300">
                <Award className="h-3 w-3" />
                {tierLabel}
              </span>
            )}
            {article.source === "epub_ahead" && (
              <span className="rounded-full border border-purple-200 bg-purple-50 px-2.5 py-0.5 text-[11px] font-medium text-purple-700 dark:border-purple-400/30 dark:bg-purple-500/15 dark:text-purple-300">
                Epub 抢先看
              </span>
            )}
            {article.pub_year && (
              <span className="rounded-full bg-slate-100 px-2.5 py-0.5 font-mono text-[11px] font-medium text-slate-600 dark:bg-white/[0.06] dark:text-slate-300">
                {article.pub_year}
              </span>
            )}
          </div>

          <div>
            <h2 className="text-base font-semibold leading-snug text-slate-900 dark:text-white">
              {article.title}
            </h2>
            <p className="mt-1.5 text-xs font-medium text-cyan-700 dark:text-cyan-400">
              {article.journal || article.journal_iso}
              {article.pub_date ? ` · ${article.pub_date}` : ""}
            </p>
            {article.authors.length > 0 && (
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                {article.authors.slice(0, 6).join(", ")}
                {article.authors.length > 6 ? " et al." : ""}
              </p>
            )}
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              onClick={() => onToggleBookmark(article)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                isBookmarked
                  ? "border-cyan-500/40 bg-cyan-500/15 text-cyan-700 dark:text-cyan-300"
                  : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50 dark:border-white/10 dark:bg-white/[0.04] dark:text-slate-200 dark:hover:bg-white/[0.08]"
              }`}
            >
              {isBookmarked ? (
                <>
                  <BookmarkCheck className="h-3.5 w-3.5" />
                  已收藏到个人空间
                </>
              ) : (
                <>
                  <Bookmark className="h-3.5 w-3.5" />
                  收藏文献
                </>
              )}
            </button>

            <button
              onClick={() => onExportRis(article.pmid)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50 dark:border-white/10 dark:bg-white/[0.04] dark:text-slate-200 dark:hover:bg-white/[0.08]"
            >
              <Download className="h-3.5 w-3.5" />
              导出 RIS
            </button>

            {article.raw_url && (
              <a
                href={article.raw_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-cyan-700 transition hover:bg-cyan-50 dark:border-white/10 dark:bg-white/[0.04] dark:text-cyan-300 dark:hover:bg-cyan-500/15"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                PubMed 原文
              </a>
            )}
          </div>

          {score && (
            <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-3.5 dark:border-white/[0.08] dark:bg-obsidian-950/80">
              <div className="mb-2 flex items-center justify-between text-xs font-semibold text-slate-700 dark:text-slate-200">
                <span>循证排序打分明细</span>
                <span className="font-mono text-cyan-700 dark:text-cyan-300">
                  综合分 {score.final_score.toFixed(3)}
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2 text-[11px] text-slate-600 dark:text-slate-400">
                <div className="rounded-lg bg-white px-2.5 py-1.5 ring-1 ring-slate-200/70 dark:bg-white/[0.04] dark:ring-white/[0.06]">
                  BM25 排名：
                  <span className="font-mono font-medium text-slate-900 dark:text-white">
                    #{score.bm25_rank ?? "-"}
                  </span>
                </div>
                <div className="rounded-lg bg-white px-2.5 py-1.5 ring-1 ring-slate-200/70 dark:bg-white/[0.04] dark:ring-white/[0.06]">
                  循证倍率：
                  <span className="font-mono font-medium text-slate-900 dark:text-white">
                    ×{score.evidence_multiplier}
                  </span>
                </div>
                <div className="rounded-lg bg-white px-2.5 py-1.5 ring-1 ring-slate-200/70 dark:bg-white/[0.04] dark:ring-white/[0.06]">
                  时效倍率：
                  <span className="font-mono font-medium text-slate-900 dark:text-white">
                    ×{score.recency_multiplier}
                  </span>
                </div>
                <div className="rounded-lg bg-white px-2.5 py-1.5 ring-1 ring-slate-200/70 dark:bg-white/[0.04] dark:ring-white/[0.06]">
                  期刊倍率：
                  <span className="font-mono font-medium text-slate-900 dark:text-white">
                    ×{score.journal_multiplier}
                  </span>
                </div>
              </div>
            </div>
          )}

          <div>
            <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500">
              Structured Abstract
            </div>
            {cleanAbstract ? (
              <div className="space-y-2.5 text-xs leading-relaxed text-slate-700 dark:text-slate-300">
                {cleanAbstract.split("\n").map((para, i) => {
                  const colonIdx = para.indexOf(":");
                  const hasLabel =
                    colonIdx > 0 &&
                    colonIdx < 24 &&
                    /^[A-Z /]+$/.test(para.slice(0, colonIdx));
                  if (hasLabel) {
                    return (
                      <p key={i}>
                        <span className="font-semibold text-slate-900 dark:text-cyan-300">
                          {para.slice(0, colonIdx + 1)}
                        </span>
                        {para.slice(colonIdx + 1)}
                      </p>
                    );
                  }
                  return <p key={i}>{para}</p>;
                })}
              </div>
            ) : (
              <p className="text-xs italic text-slate-400">PubMed 未提供该文献摘要。</p>
            )}
          </div>

          {article.mesh_terms.length > 0 && (
            <div>
              <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500">
                MeSH Terms
              </div>
              <div className="flex flex-wrap gap-1.5">
                {article.mesh_terms.slice(0, 14).map((m) => (
                  <span
                    key={m}
                    className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600 dark:bg-white/[0.06] dark:text-slate-300"
                  >
                    {m}
                  </span>
                ))}
              </div>
            </div>
          )}

          {article.doi && (
            <div className="border-t border-slate-100 pt-3 text-[11px] text-slate-400 dark:border-white/[0.06]">
              DOI: <span className="font-mono">{article.doi}</span>
            </div>
          )}
        </div>
      </aside>
    </>
  );
}
