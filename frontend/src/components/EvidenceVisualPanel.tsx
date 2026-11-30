"use client";

import { useMemo, useState } from "react";
import { Award, BarChart3, Layers, Network } from "lucide-react";
import {
  EVIDENCE_LABEL_MAP,
  JOURNAL_TIER_LABEL,
  type RetrievedHit,
} from "@/lib/types";

interface EvidenceVisualPanelProps {
  queryLabel: string;
  citations: RetrievedHit[];
  onSelectCitation: (hit: RetrievedHit) => void;
}

type VisualTab = "cards" | "graph" | "stats";

const NODE_COLORS: Record<string, string> = {
  guideline: "#10b981",
  meta_analysis: "#38bdf8",
  rct: "#818cf8",
  observational: "#f59e0b",
  review: "#94a3b8",
  other: "#64748b",
};

export function EvidenceVisualPanel({
  queryLabel,
  citations,
  onSelectCitation,
}: EvidenceVisualPanelProps) {
  const [tab, setTab] = useState<VisualTab>("cards");
  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);

  // Build lightweight deterministic radial graph: Center Query -> Papers -> Top Shared MeSH terms
  const graphData = useMemo(() => {
    const cx = 340;
    const cy = 155;
    const papers = citations.slice(0, 6);
    const meshFreq = new Map<string, string[]>();

    for (const hit of papers) {
      for (const m of hit.article.mesh_terms.slice(0, 5)) {
        if (m.toLowerCase() === "humans" || m.toLowerCase() === "adult") continue;
        const list = meshFreq.get(m) || [];
        list.push(hit.article.pmid);
        meshFreq.set(m, list);
      }
    }

    const topMesh = [...meshFreq.entries()]
      .sort((a, b) => b[1].length - a[1].length)
      .slice(0, 6);

    const paperNodes = papers.map((hit, idx) => {
      const angle = (idx / Math.max(papers.length, 1)) * Math.PI * 2 - Math.PI / 2;
      return {
        id: `p-${hit.article.pmid}`,
        pmid: hit.article.pmid,
        label: `[${hit.citation_id}] ${hit.article.journal_iso || hit.article.journal}`,
        sub: `${hit.article.pub_year || "-"} · ${hit.article.evidence_level.toUpperCase()}`,
        x: cx + Math.cos(angle) * 112,
        y: cy + Math.sin(angle) * 84,
        color: NODE_COLORS[hit.article.evidence_level] || "#64748b",
        hit,
      };
    });

    const meshNodes = topMesh.map(([term, pmids], idx) => {
      const angle =
        ((idx + 0.5) / Math.max(topMesh.length, 1)) * Math.PI * 2 - Math.PI / 2;
      return {
        id: `m-${term}`,
        label: term.length > 22 ? `${term.slice(0, 20)}…` : term,
        x: cx + Math.cos(angle) * 238,
        y: cy + Math.sin(angle) * 124,
        pmids,
      };
    });

    const edges: { from: { x: number; y: number; id: string }; to: { x: number; y: number; id: string }; kind: "core" | "mesh" }[] = [];
    for (const p of paperNodes) {
      edges.push({ from: { x: cx, y: cy, id: "center" }, to: p, kind: "core" });
    }
    for (const m of meshNodes) {
      for (const p of paperNodes) {
        if (m.pmids.includes(p.pmid)) {
          edges.push({ from: p, to: m, kind: "mesh" });
        }
      }
    }

    return { cx, cy, paperNodes, meshNodes, edges };
  }, [citations]);

  // Evidence level & year distribution stats
  const stats = useMemo(() => {
    const byEvidence = new Map<string, number>();
    const byYear = new Map<number, number>();
    for (const h of citations) {
      const ev = h.article.evidence_level;
      byEvidence.set(ev, (byEvidence.get(ev) || 0) + 1);
      if (h.article.pub_year) {
        byYear.set(h.article.pub_year, (byYear.get(h.article.pub_year) || 0) + 1);
      }
    }
    return {
      evidenceRows: [...byEvidence.entries()].sort((a, b) => b[1] - a[1]),
      yearRows: [...byYear.entries()].sort((a, b) => a[0] - b[0]),
    };
  }, [citations]);

  if (citations.length === 0) return null;

  return (
    <div className="mb-4 rounded-xl border border-scira-border/80 bg-scira-bg p-3 dark:border-scira-darkBorder dark:bg-scira-darkBg">
      {/* Tab Switcher */}
      <div className="mb-3 flex items-center justify-between">
        <div className="inline-flex rounded-full border border-scira-border bg-white p-0.5 dark:border-scira-darkBorder dark:bg-scira-darkCard">
          {[
            { id: "cards" as const, label: `循证来源 (${citations.length})`, icon: Layers },
            { id: "graph" as const, label: "MeSH 关系图谱", icon: Network },
            { id: "stats" as const, label: "证据与年份分布", icon: BarChart3 },
          ].map((t) => {
            const Icon = t.icon;
            const active = tab === t.id;
            return (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-medium transition ${
                  active
                    ? "bg-scira-ink text-white dark:bg-white dark:text-scira-ink"
                    : "text-scira-muted hover:text-scira-ink dark:text-stone-400 dark:hover:text-white"
                }`}
              >
                <Icon className="h-3 w-3" />
                {t.label}
              </button>
            );
          })}
        </div>
        <span className="hidden text-[10px] text-scira-muted sm:inline">
          点击文献卡片或图谱节点查看摘要
        </span>
      </div>

      {/* Tab 1: Scira-style Horizontal Citation Cards */}
      {tab === "cards" && (
        <div className="flex gap-2.5 overflow-x-auto pb-1">
          {citations.map((hit) => {
            const ev = EVIDENCE_LABEL_MAP[hit.article.evidence_level] || EVIDENCE_LABEL_MAP.other;
            const tier = JOURNAL_TIER_LABEL[hit.article.journal_tier];
            return (
              <button
                key={hit.article.pmid}
                onClick={() => onSelectCitation(hit)}
                className="group w-60 shrink-0 rounded-xl border border-slate-200/90 bg-white p-3 text-left transition hover:border-cyan-500/60 hover:shadow-glow dark:border-white/[0.08] dark:bg-obsidian-850/90 dark:hover:border-cyan-400/50"
              >
                <div className="flex items-center justify-between gap-1">
                  <div className="flex items-center gap-1.5">
                    <span className="rounded bg-cyan-600 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-white dark:bg-cyan-500/20 dark:text-cyan-300">
                      [{hit.citation_id}]
                    </span>
                    <span className="rounded-full border px-1.5 py-0.5 text-[10px] font-medium dark:border-white/10 dark:bg-white/[0.04] dark:text-slate-300">
                      {ev.label}
                    </span>
                  </div>
                  {tier && (
                    <Award className="h-3.5 w-3.5 text-amber-500 dark:text-amber-400" />
                  )}
                </div>
                <div className="mt-2 line-clamp-2 text-xs font-medium leading-snug text-slate-800 group-hover:text-cyan-700 dark:text-slate-100 dark:group-hover:text-cyan-300">
                  {hit.article.title}
                </div>
                <div className="mt-2 flex items-center justify-between text-[10px] text-slate-400">
                  <span className="truncate font-medium text-slate-500 dark:text-slate-400">
                    {hit.article.journal_iso || hit.article.journal}
                  </span>
                  <span className="shrink-0 font-mono text-cyan-700 dark:text-cyan-400">
                    {hit.article.pub_year || "-"} · {hit.score.final_score.toFixed(2)}
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      )}

      {/* Tab 2: Interactive SVG MeSH & Literature Knowledge Graph */}
      {tab === "graph" && (
        <div className="overflow-hidden rounded-lg border border-slate-200/70 bg-white dark:border-white/[0.06] dark:bg-obsidian-950">
          <svg viewBox="0 0 680 310" className="h-64 w-full select-none">
            <defs>
              <radialGradient id="centerGlow" cx="50%" cy="50%" r="50%">
                <stop offset="0%" stopColor="#06b6d4" stopOpacity="0.35" />
                <stop offset="100%" stopColor="#06b6d4" stopOpacity="0" />
              </radialGradient>
            </defs>

            {/* Ambient center glow */}
            <circle cx={graphData.cx} cy={graphData.cy} r={85} fill="url(#centerGlow)" />

            {/* Edges */}
            {graphData.edges.map((edge, i) => {
              const highlighted =
                hoveredNodeId &&
                (edge.from.id === hoveredNodeId || edge.to.id === hoveredNodeId);
              return (
                <line
                  key={i}
                  x1={edge.from.x}
                  y1={edge.from.y}
                  x2={edge.to.x}
                  y2={edge.to.y}
                  stroke={
                    highlighted
                      ? "#22d3ee"
                      : edge.kind === "core"
                        ? "rgba(56, 189, 248, 0.35)"
                        : "rgba(148, 163, 184, 0.22)"
                  }
                  strokeWidth={highlighted ? 2 : edge.kind === "core" ? 1.4 : 1}
                  strokeDasharray={edge.kind === "mesh" ? "3 3" : undefined}
                />
              );
            })}

            {/* Center Query Node */}
            <g>
              <circle
                cx={graphData.cx}
                cy={graphData.cy}
                r={26}
                fill="#0891b2"
                stroke="#67e8f9"
                strokeWidth={1.5}
              />
              <text
                x={graphData.cx}
                y={graphData.cy + 3}
                textAnchor="middle"
                className="fill-white text-[9px] font-semibold"
              >
                {queryLabel.slice(0, 8)}
              </text>
            </g>

            {/* Literature Nodes (clickable -> opens Right Evidence Drawer) */}
            {graphData.paperNodes.map((node) => {
              const active = hoveredNodeId === node.id;
              return (
                <g
                  key={node.id}
                  onMouseEnter={() => setHoveredNodeId(node.id)}
                  onMouseLeave={() => setHoveredNodeId(null)}
                  onClick={() => onSelectCitation(node.hit)}
                  className="cursor-pointer"
                >
                  <circle
                    cx={node.x}
                    cy={node.y}
                    r={active ? 18 : 15}
                    fill={node.color}
                    fillOpacity={0.9}
                    stroke="#ffffff"
                    strokeOpacity={0.6}
                    strokeWidth={active ? 2 : 1}
                  />
                  <text
                    x={node.x}
                    y={node.y + 3}
                    textAnchor="middle"
                    className="fill-white font-mono text-[9px] font-bold"
                  >
                    [{node.hit.citation_id}]
                  </text>
                  <text
                    x={node.x}
                    y={node.y + 28}
                    textAnchor="middle"
                    className="fill-slate-600 text-[9px] font-medium dark:fill-slate-300"
                  >
                    {node.hit.article.journal_iso.slice(0, 16) || `PMID ${node.pmid}`}
                  </text>
                </g>
              );
            })}

            {/* Outer MeSH Term Nodes */}
            {graphData.meshNodes.map((m) => {
              const active = hoveredNodeId === m.id;
              return (
                <g
                  key={m.id}
                  onMouseEnter={() => setHoveredNodeId(m.id)}
                  onMouseLeave={() => setHoveredNodeId(null)}
                >
                  <rect
                    x={m.x - 56}
                    y={m.y - 11}
                    width={112}
                    height={22}
                    rx={11}
                    fill={active ? "rgba(6, 182, 212, 0.25)" : "rgba(15, 23, 42, 0.72)"}
                    stroke={active ? "#22d3ee" : "rgba(148, 163, 184, 0.35)"}
                    strokeWidth={1}
                  />
                  <text
                    x={m.x}
                    y={m.y + 3}
                    textAnchor="middle"
                    className="fill-slate-100 text-[9px]"
                  >
                    {m.label}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>
      )}

      {/* Tab 3: Evidence Pyramid & Publication Year Bars */}
      {tab === "stats" && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="rounded-lg border border-slate-200/70 bg-white p-3 dark:border-white/[0.06] dark:bg-obsidian-950">
            <div className="mb-2 text-[11px] font-semibold text-slate-600 dark:text-slate-300">
              循证医学等级分布
            </div>
            <div className="space-y-2">
              {stats.evidenceRows.map(([ev, count]) => {
                const meta =
                  EVIDENCE_LABEL_MAP[ev as keyof typeof EVIDENCE_LABEL_MAP] ||
                  EVIDENCE_LABEL_MAP.other;
                const pct = Math.round((count / citations.length) * 100);
                return (
                  <div key={ev} className="space-y-1">
                    <div className="flex justify-between text-[11px] text-slate-600 dark:text-slate-400">
                      <span>{meta.label}</span>
                      <span className="font-mono">
                        {count} 篇 ({pct}%)
                      </span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded-full bg-slate-100 dark:bg-white/[0.06]">
                      <div
                        className="h-full rounded-full bg-gradient-to-r from-cyan-500 to-indigo-500"
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="rounded-lg border border-slate-200/70 bg-white p-3 dark:border-white/[0.06] dark:bg-obsidian-950">
            <div className="mb-2 text-[11px] font-semibold text-slate-600 dark:text-slate-300">
              发表年份分布
            </div>
            <div className="flex h-24 items-end gap-2 pt-2">
              {stats.yearRows.map(([year, count]) => {
                const maxC = Math.max(...stats.yearRows.map((r) => r[1]), 1);
                const hPct = Math.max(18, Math.round((count / maxC) * 100));
                return (
                  <div key={year} className="flex flex-1 flex-col items-center gap-1">
                    <span className="font-mono text-[10px] text-cyan-600 dark:text-cyan-400">
                      {count}
                    </span>
                    <div
                      className="w-full max-w-[28px] rounded-t-md bg-gradient-to-t from-cyan-600 to-cyan-400/80"
                      style={{ height: `${hPct}%` }}
                    />
                    <span className="font-mono text-[10px] text-slate-400">{year}</span>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
