"use client";

import { Bookmark, Download, Trash2 } from "lucide-react";
import {
  EVIDENCE_LABEL_MAP,
  type EnrichedBookmark,
  type PubMedArticle,
} from "@/lib/types";
import { downloadRis } from "@/lib/api";

interface BookmarksViewProps {
  bookmarks: EnrichedBookmark[];
  onSelectArticle: (article: PubMedArticle) => void;
  onRemoveBookmark: (pmid: string) => void;
}

export function BookmarksView({
  bookmarks,
  onSelectArticle,
  onRemoveBookmark,
}: BookmarksViewProps) {
  const validPmids = bookmarks.map((b) => b.bookmark.pmid);

  return (
    <div className="flex h-screen min-w-0 flex-1 flex-col bg-scira-bg dark:bg-scira-darkBg">
      <header className="flex h-12 items-center justify-between border-b border-scira-border/70 bg-scira-bg px-6 dark:border-scira-darkBorder dark:bg-scira-darkBg">
        <div className="flex items-center gap-2">
          <Bookmark className="h-4 w-4 text-scira-espresso dark:text-amber-300" />
          <h1 className="text-sm font-medium text-scira-ink dark:text-white">
            个人收藏
          </h1>
          <span className="rounded-full bg-scira-sidebar px-2 py-0.5 font-mono text-[11px] text-scira-muted dark:bg-white/[0.08] dark:text-stone-300">
            {bookmarks.length} 篇
          </span>
        </div>
        {validPmids.length > 0 && (
          <button
            onClick={() => void downloadRis(validPmids)}
            className="inline-flex items-center gap-1.5 rounded-full bg-scira-espresso px-3.5 py-1.5 text-xs font-medium text-white transition hover:bg-scira-espressoHover"
          >
            <Download className="h-3.5 w-3.5" />
            全部导出 EndNote (.ris)
          </button>
        )}
      </header>

      <div className="flex-1 overflow-y-auto px-6 py-5">
        <div className="mx-auto max-w-4xl space-y-3">
          {bookmarks.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-300 bg-white py-16 text-center dark:border-white/10 dark:bg-obsidian-900/60">
              <p className="text-sm font-medium text-slate-700 dark:text-slate-200">
                个人空间暂未收藏文献
              </p>
              <p className="mt-1 text-xs text-slate-400">
                在循证问答右侧证据抽屉或文献库中点击「收藏文献」，即可在此集中管理并一键导出 EndNote (.ris)。
              </p>
            </div>
          ) : (
            bookmarks.map(({ bookmark, article }) => {
              const ev = article
                ? EVIDENCE_LABEL_MAP[article.evidence_level] || EVIDENCE_LABEL_MAP.other
                : null;
              return (
                <div
                  key={bookmark.pmid}
                  onClick={() => article && onSelectArticle(article)}
                  className="flex cursor-pointer items-start justify-between gap-4 rounded-xl border border-slate-200/90 bg-white/95 p-4 transition hover:border-cyan-500/50 hover:shadow-glow dark:border-white/[0.08] dark:bg-obsidian-900/90 dark:hover:border-cyan-400/40"
                >
                  <div className="min-w-0 flex-1">
                    <div className="mb-1 flex flex-wrap items-center gap-2">
                      {ev && (
                        <span
                          className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${ev.badge} dark:border-cyan-500/30 dark:bg-cyan-500/10 dark:text-cyan-300`}
                        >
                          {ev.label}
                        </span>
                      )}
                      <span className="font-mono text-[11px] text-slate-400">
                        PMID: {bookmark.pmid}
                      </span>
                      {article && (
                        <span className="text-xs font-medium text-cyan-700 dark:text-cyan-400">
                          {article.journal_iso || article.journal} · {article.pub_year || "-"}
                        </span>
                      )}
                    </div>
                    <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
                      {article?.title || `PMID ${bookmark.pmid}`}
                    </h3>
                    {bookmark.note && (
                      <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                        备注：{bookmark.note}
                      </p>
                    )}
                  </div>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      onRemoveBookmark(bookmark.pmid);
                    }}
                    className="rounded-lg p-1.5 text-slate-400 hover:bg-red-500/15 hover:text-red-400"
                    title="移除收藏"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
