"use client";

import React from "react";
import type { RetrievedHit } from "@/lib/types";

interface MarkdownWithCitationsProps {
  content: string;
  citations: RetrievedHit[];
  onClickCitation: (hit: RetrievedHit) => void;
}

export function MarkdownWithCitations({
  content,
  citations,
  onClickCitation,
}: MarkdownWithCitationsProps) {
  const citationMap = new Map<number, RetrievedHit>();
  for (const h of citations) {
    citationMap.set(h.citation_id, h);
  }

  const renderInline = (text: string): React.ReactNode[] => {
    const pattern = /(\[\d+\]|\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g;
    const parts = text.split(pattern);

    return parts.map((part, idx) => {
      if (!part) return null;

      const citeMatch = /^\[(\d+)\]$/.exec(part);
      if (citeMatch) {
        const num = Number(citeMatch[1]);
        const hit = citationMap.get(num);
        if (hit) {
          return (
            <button
              key={idx}
              type="button"
              onClick={() => onClickCitation(hit)}
              title={`${hit.article.title} (${hit.article.pub_year || "-"})`}
              className="mx-0.5 inline-flex -translate-y-0.5 items-center rounded-md bg-scira-amberBg px-1.5 py-0.5 font-mono text-[11px] font-semibold text-scira-amberText transition hover:bg-scira-espresso hover:text-white dark:bg-amber-500/20 dark:text-amber-300 dark:hover:bg-amber-400 dark:hover:text-black"
            >
              [{num}]
            </button>
          );
        }
      }

      if (part.startsWith("**") && part.endsWith("**")) {
        return (
          <strong key={idx} className="font-semibold text-scira-ink dark:text-white">
            {renderInline(part.slice(2, -2))}
          </strong>
        );
      }

      if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
        return (
          <em key={idx} className="italic text-scira-muted dark:text-stone-400">
            {part.slice(1, -1)}
          </em>
        );
      }

      if (part.startsWith("`") && part.endsWith("`")) {
        return (
          <code
            key={idx}
            className="rounded bg-scira-sidebar px-1.5 py-0.5 font-mono text-[11px] text-scira-espresso dark:bg-white/[0.08] dark:text-amber-200"
          >
            {part.slice(1, -1)}
          </code>
        );
      }

      return <React.Fragment key={idx}>{part}</React.Fragment>;
    });
  };

  const lines = content.split("\n");
  return (
    <div className="space-y-2.5 text-[14px] leading-relaxed text-[#2C2B28] dark:text-stone-200">
      {lines.map((rawLine, idx) => {
        const line = rawLine.trim();
        if (!line) return <div key={idx} className="h-1" />;

        if (line.startsWith("### ")) {
          return (
            <h3
              key={idx}
              className="pt-2 text-[15px] font-semibold tracking-tight text-scira-ink dark:text-white"
            >
              {renderInline(line.slice(4))}
            </h3>
          );
        }
        if (line.startsWith("## ")) {
          return (
            <h2
              key={idx}
              className="pt-2 text-base font-semibold tracking-tight text-scira-ink dark:text-white"
            >
              {renderInline(line.slice(3))}
            </h2>
          );
        }
        if (line.startsWith("> ")) {
          return (
            <blockquote
              key={idx}
              className="rounded-r-lg border-l-2 border-scira-espresso/40 bg-scira-sidebar/70 py-1.5 pl-3 pr-2 text-xs text-scira-muted dark:border-amber-500/40 dark:bg-white/[0.04] dark:text-stone-300"
            >
              {renderInline(line.slice(2))}
            </blockquote>
          );
        }
        if (line.startsWith("- ")) {
          return (
            <div key={idx} className="flex gap-2.5 pl-1">
              <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-scira-espresso dark:bg-amber-400" />
              <div className="flex-1">{renderInline(line.slice(2))}</div>
            </div>
          );
        }

        return <p key={idx}>{renderInline(line)}</p>;
      })}
    </div>
  );
}
