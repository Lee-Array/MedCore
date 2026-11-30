"use client";

import { useState, useRef, useEffect } from "react";
import {
  ArrowUp,
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  Cpu,
  Download,
  FileDown,
  Globe,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Wrench,
} from "lucide-react";
import type {
  ChatMessage,
  EvidenceLevel,
  PluginInfo,
  RetrievedHit,
  SearchFilters,
  SkillInfo,
} from "@/lib/types";
import {
  downloadRis,
  getConversationDocxUrl,
  getConversationMarkdownUrl,
  getConversationPptxUrl,
} from "@/lib/api";
import { MarkdownWithCitations } from "./MarkdownWithCitations";
import { EvidenceVisualPanel } from "./EvidenceVisualPanel";

const CATEGORY_TABS: {
  id: string;
  label: string;
  prompts: string[];
}[] = [
  {
    id: "trauma",
    label: "急诊创伤",
    prompts: [
      "2020年后创伤失血性休克氨甲环酸最新RCT",
      "创伤性颅脑损伤颅内压监测最新指南",
      "严重多发伤损伤控制复苏输血比例 RCT",
      "失血性休克早期钙剂补充循证证据",
    ],
  },
  {
    id: "icu",
    label: "ICU 重症",
    prompts: [
      "急性呼吸窘迫综合征 ARDS 机械通气指南",
      "俯卧位通气在重度 ARDS 中的最新 Meta 分析",
      "重症患者急性肾损伤 CRRT 启动时机 RCT",
      "ECMO 在难治性呼吸衰竭中的最新共识",
    ],
  },
  {
    id: "sepsis",
    label: "脓毒症",
    prompts: [
      "2022年后脓毒症休克去甲肾上腺素最新RCT",
      "脓毒症休克联合血管加压素治疗时机指南",
      "脓毒症休克糖皮质激素最新 Meta 分析",
      "脓毒症限制性液体复苏对比开放补液 RCT",
    ],
  },
  {
    id: "cardio",
    label: "心血管",
    prompts: [
      "急性心肌梗死抗栓与抗凝治疗最新指南",
      "心源性休克机械循环支持最新 RCT",
      "房颤患者合并冠心病抗凝方案共识",
      "心力衰竭 SGLT2 抑制剂临床指南证据",
    ],
  },
  {
    id: "neuro",
    label: "神经急诊",
    prompts: [
      "2022年后缺血性卒中溶栓最新指南或RCT",
      "大核心梗死血管内取栓治疗最新 RCT",
      "急性脑出血降压目标循证指南",
      "心脏骤停后目标体温管理最新 RCT",
    ],
  },
];

const PIPELINE_STEPS = [
  { id: 1, label: "MeSH 解析" },
  { id: 2, label: "混合召回" },
  { id: 3, label: "撤稿/动物拦截" },
  { id: 4, label: "循证加权" },
  { id: 5, label: "PMID 核验" },
];

interface ChatWorkbenchProps {
  messages: ChatMessage[];
  activeConversationId: string | null;
  isStreaming: boolean;
  plugins?: PluginInfo[];
  skills?: SkillInfo[];
  onTogglePlugin?: (pluginId: string, enabled: boolean) => void;
  onToggleSkill?: (skillId: string, enabled: boolean) => void;
  onReloadSkills?: () => void;
  onSend: (query: string, options: { liveBackfill: boolean; filters: SearchFilters }) => void;
  onSelectCitation: (hit: RetrievedHit) => void;
  onOpenLibrary: () => void;
}

export function ChatWorkbench({
  messages,
  activeConversationId,
  isStreaming,
  plugins = [],
  skills = [],
  onTogglePlugin,
  onToggleSkill,
  onReloadSkills,
  onSend,
  onSelectCitation,
  onOpenLibrary,
}: ChatWorkbenchProps) {
  const [input, setInput] = useState("");
  const [activeCategory, setActiveCategory] = useState("trauma");
  const [liveBackfill, setLiveBackfill] = useState(true);
  const [humansOnly, setHumansOnly] = useState(true);
  const [evidenceFilter, setEvidenceFilter] = useState<string>("all");
  const [yearGte, setYearGte] = useState<string>("");
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [showHarnessPanel, setShowHarnessPanel] = useState(false);
  const [expandedPlans, setExpandedPlans] = useState<Record<string, boolean>>({});
  const [expandedTraces, setExpandedTraces] = useState<Record<string, boolean>>({});
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const enabledPluginCount = plugins.filter((p) => p.enabled).length;
  const enabledSkillCount = skills.filter((s) => s.enabled).length;

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const handleSubmit = (q?: string) => {
    const text = (q ?? input).trim();
    if (!text || isStreaming) return;
    const filters: SearchFilters = {
      humans_only: humansOnly,
      year_gte: yearGte ? Number(yearGte) : undefined,
      evidence_levels:
        evidenceFilter !== "all" ? [evidenceFilter as EvidenceLevel] : undefined,
    };
    onSend(text, { liveBackfill, filters });
    setInput("");
  };

  const getCompletedStepCount = (msg: ChatMessage): number => {
    if (!msg.isStreaming && msg.verification) return 5;
    if (msg.content) return 4;
    if (msg.citations.length > 0) return 4;
    if (msg.plan) return 2;
    return 1;
  };

  const currentTab =
    CATEGORY_TABS.find((t) => t.id === activeCategory) || CATEGORY_TABS[0];

  const renderSciraComposer = (centered: boolean) => (
    <div
      className={`w-full rounded-[22px] border border-scira-border bg-white px-4 pb-3 pt-3.5 shadow-[0_2px_14px_rgba(0,0,0,0.04)] transition focus-within:border-[#CFCBC4] dark:border-scira-darkBorder dark:bg-scira-darkCard ${
        centered ? "max-w-[660px]" : "mx-auto max-w-3xl"
      }`}
    >
      <textarea
        rows={centered ? 2 : 2}
        value={input}
        onChange={(e) => setInput(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            handleSubmit();
          }
        }}
        placeholder="@ 指定医学文献源或科室，输入中英文临床问题开始循证检索..."
        className="w-full resize-none border-0 bg-transparent text-[15px] text-scira-ink placeholder:text-[#9A9893] focus:outline-none dark:text-white dark:placeholder:text-stone-500"
      />

      {/* Exact Scira Composer Bottom Action Row */}
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
        {/* Left: '+' circle + Warm Amber Mode Selector Pill */}
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowAdvanced((v) => !v)}
            title="展开年份与高级过滤"
            className="flex h-8 w-8 items-center justify-center rounded-full bg-scira-sidebar text-scira-muted transition hover:bg-scira-pill hover:text-scira-ink dark:bg-white/[0.07] dark:text-stone-300"
          >
            <Plus className="h-4 w-4" />
          </button>

          <div className="inline-flex items-center gap-1 rounded-full bg-scira-amberBg px-3 py-1.5 text-xs font-medium text-scira-amberText dark:bg-amber-500/20 dark:text-amber-300">
            <Globe className="h-3.5 w-3.5" />
            <select
              value={evidenceFilter}
              onChange={(e) => setEvidenceFilter(e.target.value)}
              className="cursor-pointer bg-transparent pr-1 text-xs font-medium text-scira-amberText focus:outline-none dark:text-amber-300"
            >
              <option value="all">PubMed 循证</option>
              <option value="guideline">临床指南</option>
              <option value="meta_analysis">Meta 分析</option>
              <option value="rct">仅 RCT</option>
            </select>
          </div>

          <button
            type="button"
            onClick={() => setShowHarnessPanel((v) => !v)}
            title="管理已启用的插件与临床 Skills"
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1.5 text-xs font-medium transition ${
              showHarnessPanel
                ? "border-scira-ink bg-scira-ink text-white dark:border-white dark:bg-white dark:text-scira-ink"
                : "border-scira-border bg-scira-bg text-scira-ink hover:bg-scira-sidebar dark:border-scira-darkBorder dark:bg-white/[0.06] dark:text-stone-200"
            }`}
          >
            <Cpu className="h-3.5 w-3.5" />
            <span>
              插件 {enabledPluginCount}/{plugins.length} · Skills {enabledSkillCount}
            </span>
          </button>

          {showAdvanced && (
            <input
              type="number"
              placeholder="年份 ≥"
              value={yearGte}
              onChange={(e) => setYearGte(e.target.value)}
              className="w-20 rounded-full border border-scira-border bg-scira-bg px-2.5 py-1 font-mono text-xs text-scira-ink focus:outline-none dark:border-scira-darkBorder dark:bg-scira-darkBg dark:text-white"
            />
          )}
        </div>

        {/* Right: Clean Neutral Pill Controls + Espresso Brown Submit Button */}
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setHumansOnly((v) => !v)}
            className={`hidden rounded-full px-2.5 py-1 text-xs transition sm:inline-flex ${
              humansOnly
                ? "text-scira-ink dark:text-stone-200"
                : "text-scira-muted line-through dark:text-stone-500"
            }`}
            title="过滤动物实验与兽医研究"
          >
            仅人类
          </button>

          <button
            type="button"
            onClick={() => setLiveBackfill((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-full border border-scira-border bg-scira-bg px-3 py-1.5 text-xs font-medium text-scira-ink transition hover:bg-scira-sidebar dark:border-scira-darkBorder dark:bg-white/[0.06] dark:text-stone-200"
          >
            <Sparkles className="h-3 w-3 opacity-70" />
            <span>{liveBackfill ? "PubMed 实时" : "仅本地库"}</span>
          </button>

          <button
            onClick={() => handleSubmit()}
            disabled={isStreaming || !input.trim()}
            title="发起循证检索"
            className="flex h-9 w-9 items-center justify-center rounded-xl bg-scira-espresso text-white shadow-sm transition hover:bg-scira-espressoHover disabled:cursor-not-allowed disabled:opacity-40"
          >
            {isStreaming ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <ArrowUp className="h-4 w-4" />
            )}
          </button>
        </div>
      </div>

      {/* Collapsible Harness Plugins & Clinical Skills Manager */}
      {showHarnessPanel && (
        <div className="mt-3 grid grid-cols-1 gap-3 border-t border-scira-border/70 pt-3 text-xs dark:border-scira-darkBorder sm:grid-cols-2">
          <div>
            <div className="mb-1.5 flex items-center justify-between font-medium text-scira-ink dark:text-stone-200">
              <span className="flex items-center gap-1">
                <Wrench className="h-3.5 w-3.5 text-scira-muted" />
                工具插件 ({enabledPluginCount}/{plugins.length})
              </span>
            </div>
            <div className="space-y-1.5">
              {plugins.map((p) => (
                <label
                  key={p.id}
                  className="flex cursor-pointer items-start justify-between gap-2 rounded-xl border border-scira-border/70 bg-scira-bg px-2.5 py-2 dark:border-scira-darkBorder dark:bg-scira-darkBg"
                >
                  <div className="min-w-0">
                    <div className="font-medium text-scira-ink dark:text-white">{p.name}</div>
                    <div className="truncate text-[11px] text-scira-muted dark:text-stone-400">
                      {p.description}
                    </div>
                  </div>
                  <input
                    type="checkbox"
                    checked={p.enabled}
                    onChange={(e) => onTogglePlugin?.(p.id, e.target.checked)}
                    className="mt-0.5 accent-scira-espresso"
                  />
                </label>
              ))}
            </div>
          </div>

          <div>
            <div className="mb-1.5 flex items-center justify-between font-medium text-scira-ink dark:text-stone-200">
              <span className="flex items-center gap-1">
                <BookOpen className="h-3.5 w-3.5 text-scira-muted" />
                临床 Skills ({enabledSkillCount}/{skills.length})
              </span>
              {onReloadSkills && (
                <button
                  type="button"
                  onClick={onReloadSkills}
                  className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] text-scira-muted transition hover:bg-scira-sidebar hover:text-scira-ink dark:text-stone-400"
                >
                  <RefreshCw className="h-3 w-3" />
                  热重载
                </button>
              )}
            </div>
            <div className="space-y-1.5">
              {skills.map((s) => (
                <label
                  key={s.id}
                  className="flex cursor-pointer items-start justify-between gap-2 rounded-xl border border-scira-border/70 bg-scira-bg px-2.5 py-2 dark:border-scira-darkBorder dark:bg-scira-darkBg"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 font-medium text-scira-ink dark:text-white">
                      <span>{s.name}</span>
                      <span className="rounded bg-scira-sidebar px-1 py-0.5 font-mono text-[10px] text-scira-muted dark:bg-white/10">
                        @{s.id}
                      </span>
                    </div>
                    <div className="truncate text-[11px] text-scira-muted dark:text-stone-400">
                      {s.description}
                    </div>
                  </div>
                  <input
                    type="checkbox"
                    checked={s.enabled}
                    onChange={(e) => onToggleSkill?.(s.id, e.target.checked)}
                    className="mt-0.5 accent-scira-espresso"
                  />
                </label>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );

  return (
    <div className="flex h-screen min-w-0 flex-1 flex-col bg-scira-bg dark:bg-scira-darkBg">
      {/* Ultra-Minimal Scira Top Header */}
      <header className="flex h-12 shrink-0 items-center justify-between border-b border-scira-border/70 px-5 dark:border-scira-darkBorder">
        <span className="text-xs font-medium text-scira-muted dark:text-stone-400">Home</span>

        {/* Centered Search Everything Pill */}
        <button
          onClick={onOpenLibrary}
          className="hidden w-72 items-center justify-between rounded-full border border-scira-border bg-white px-3.5 py-1.5 text-xs text-scira-muted transition hover:border-[#D4D1CA] dark:border-scira-darkBorder dark:bg-scira-darkCard dark:text-stone-400 sm:flex"
        >
          <span className="flex items-center gap-2">
            <Search className="h-3.5 w-3.5" />
            Search everything..
          </span>
          <span className="flex items-center gap-0.5 font-mono text-[10px]">
            <kbd className="rounded bg-scira-sidebar px-1 py-0.5 dark:bg-white/10">⌘</kbd>
            <kbd className="rounded bg-scira-sidebar px-1 py-0.5 dark:bg-white/10">K</kbd>
          </span>
        </button>

        <div className="flex items-center gap-2">
          {activeConversationId ? (
            <div className="flex items-center gap-1.5">
              <a
                href={getConversationDocxUrl(activeConversationId)}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 rounded-full border border-scira-border bg-white px-2.5 py-1 text-[11px] font-medium text-scira-ink transition hover:bg-scira-sidebar dark:border-scira-darkBorder dark:bg-scira-darkCard dark:text-stone-200"
              >
                <FileDown className="h-3 w-3" />
                Word
              </a>
              <a
                href={getConversationPptxUrl(activeConversationId)}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 rounded-full border border-scira-border bg-white px-2.5 py-1 text-[11px] font-medium text-scira-ink transition hover:bg-scira-sidebar dark:border-scira-darkBorder dark:bg-scira-darkCard dark:text-stone-200"
              >
                <FileDown className="h-3 w-3" />
                PPT
              </a>
              <a
                href={getConversationMarkdownUrl(activeConversationId)}
                target="_blank"
                rel="noreferrer"
                className="hidden items-center gap-1 rounded-full border border-scira-border bg-white px-2.5 py-1 text-[11px] font-medium text-scira-muted transition hover:text-scira-ink dark:border-scira-darkBorder dark:bg-scira-darkCard dark:text-stone-300 sm:inline-flex"
              >
                MD
              </a>
            </div>
          ) : (
            <button
              onClick={() => setShowAdvanced((v) => !v)}
              title="高级检索选项"
              className="flex h-8 w-8 items-center justify-center rounded-full border border-scira-border bg-white text-scira-muted transition hover:text-scira-ink dark:border-scira-darkBorder dark:bg-scira-darkCard dark:text-stone-400"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </header>

      {/* Main Content */}
      <div className="flex-1 overflow-y-auto px-6 py-6">
        {messages.length === 0 ? (
          /* 1:1 Scira Minimalist Centered Home */
          <div className="mx-auto flex min-h-full max-w-[680px] flex-col items-center justify-center pb-16">
            <h1 className="mb-6 text-[44px] font-normal tracking-tight text-scira-ink dark:text-white">
              medcore
            </h1>

            {renderSciraComposer(true)}

            {/* Category Tabs: Active Black Pill + Clean Muted Labels */}
            <div className="mt-6 flex flex-wrap items-center justify-center gap-2">
              {CATEGORY_TABS.map((tab) => {
                const active = tab.id === activeCategory;
                return (
                  <button
                    key={tab.id}
                    onClick={() => setActiveCategory(tab.id)}
                    className={`rounded-full px-3.5 py-1.5 text-xs font-medium transition ${
                      active
                        ? "bg-scira-ink text-white dark:bg-white dark:text-scira-ink"
                        : "text-scira-muted hover:text-scira-ink dark:text-stone-400 dark:hover:text-white"
                    }`}
                  >
                    {tab.label}
                  </button>
                );
              })}
            </div>

            {/* Compact Single-Line Prompt Chips (Exact Scira 2x2 pill style) */}
            <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
              {currentTab.prompts.map((prompt) => (
                <button
                  key={prompt}
                  onClick={() => handleSubmit(prompt)}
                  className="inline-flex items-center gap-2 rounded-full border border-scira-border bg-white px-3.5 py-2 text-xs text-[#2E2D2A] shadow-[0_1px_2px_rgba(0,0,0,0.03)] transition hover:border-[#CFCBC4] hover:bg-[#F7F6F2] dark:border-scira-darkBorder dark:bg-scira-darkCard dark:text-stone-200 dark:hover:bg-white/[0.08]"
                >
                  <Sparkles className="h-3 w-3 shrink-0 text-scira-muted" />
                  <span>{prompt}</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          /* Active Clinical Thread */
          <div className="mx-auto max-w-3xl space-y-6">
            {messages.map((msg) => {
              if (msg.role === "user") {
                return (
                  <div key={msg.id} className="pt-2">
                    <h2 className="text-xl font-medium tracking-tight text-scira-ink dark:text-white">
                      {msg.content}
                    </h2>
                  </div>
                );
              }

              const planOpen = !!expandedPlans[msg.id];
              const doneSteps = getCompletedStepCount(msg);

              return (
                <div
                  key={msg.id}
                  className="rounded-2xl border border-scira-border bg-white p-5 shadow-[0_1px_4px_rgba(0,0,0,0.03)] dark:border-scira-darkBorder dark:bg-scira-darkCard"
                >
                  {/* Clean Minimal 5-Stage Research Pipeline */}
                  <div className="mb-4 flex flex-wrap items-center gap-1.5">
                    {PIPELINE_STEPS.map((step, i) => {
                      const isDone = doneSteps >= step.id;
                      const isActive = msg.isStreaming && doneSteps === step.id - 1;
                      return (
                        <div key={step.id} className="flex items-center gap-1.5">
                          <span
                            className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                              isDone
                                ? "bg-scira-sidebar text-scira-ink dark:bg-white/[0.08] dark:text-stone-200"
                                : isActive
                                  ? "bg-scira-amberBg text-scira-amberText dark:bg-amber-500/20 dark:text-amber-300"
                                  : "text-scira-muted/60 dark:text-stone-600"
                            }`}
                          >
                            {isDone ? (
                              <Check className="h-2.5 w-2.5 text-emerald-600 dark:text-emerald-400" />
                            ) : isActive ? (
                              <Loader2 className="h-2.5 w-2.5 animate-spin" />
                            ) : (
                              <span className="font-mono">{step.id}</span>
                            )}
                            {step.label}
                          </span>
                          {i < PIPELINE_STEPS.length - 1 && (
                            <span className="text-scira-border dark:text-stone-700">·</span>
                          )}
                        </div>
                      );
                    })}
                  </div>

                  {/* Grok-Style Collapsible Agent Execution Trace */}
                  {msg.trace && msg.trace.length > 0 && (() => {
                    const traceOpen = expandedTraces[msg.id] ?? Boolean(msg.isStreaming);
                    return (
                      <div className="mb-3 rounded-xl border border-scira-border/80 bg-scira-bg/80 dark:border-scira-darkBorder dark:bg-scira-darkBg">
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedTraces((prev) => ({ ...prev, [msg.id]: !traceOpen }))
                          }
                          className="flex w-full items-center justify-between px-3.5 py-2 text-xs text-scira-muted dark:text-stone-300"
                        >
                          <span className="flex items-center gap-1.5 font-medium text-scira-ink dark:text-stone-200">
                            {traceOpen ? (
                              <ChevronDown className="h-3.5 w-3.5" />
                            ) : (
                              <ChevronRight className="h-3.5 w-3.5" />
                            )}
                            {msg.isStreaming ? (
                              <Loader2 className="h-3 w-3 animate-spin text-scira-amberText" />
                            ) : (
                              <Cpu className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
                            )}
                            <span>
                              {msg.isStreaming
                                ? msg.statusMessage || "Agent Harness 正在编排工具与循证核验..."
                                : `Agent 执行轨迹（${msg.trace.length} 步）`}
                            </span>
                          </span>
                          {msg.loadedSkills && msg.loadedSkills.length > 0 && (
                            <span className="rounded-full bg-scira-amberBg px-2 py-0.5 text-[10px] font-medium text-scira-amberText dark:bg-amber-500/20 dark:text-amber-300">
                              Skill: {msg.loadedSkills.map((s) => s.name).join(" · ")}
                            </span>
                          )}
                        </button>
                        {traceOpen && (
                          <div className="space-y-1.5 border-t border-scira-border/70 px-3.5 py-2.5 text-[11px] dark:border-scira-darkBorder">
                            {msg.trace.map((item) => (
                              <div key={item.id} className="flex items-start justify-between gap-2">
                                <div className="flex items-start gap-2 text-scira-ink dark:text-stone-200">
                                  {item.status === "running" ? (
                                    <Loader2 className="mt-0.5 h-3 w-3 shrink-0 animate-spin text-scira-amberText" />
                                  ) : item.kind === "skill" ? (
                                    <BookOpen className="mt-0.5 h-3 w-3 shrink-0 text-scira-amberText" />
                                  ) : (
                                    <Check className="mt-0.5 h-3 w-3 shrink-0 text-emerald-600 dark:text-emerald-400" />
                                  )}
                                  <div>
                                    <span className="font-medium">{item.title}</span>
                                    {item.detail && (
                                      <span className="ml-1.5 text-scira-muted dark:text-stone-400">
                                        {item.detail}
                                      </span>
                                    )}
                                  </div>
                                </div>
                                {typeof item.duration_ms === "number" && item.duration_ms > 0 && (
                                  <span className="shrink-0 font-mono text-[10px] text-scira-muted">
                                    {item.duration_ms}ms
                                  </span>
                                )}
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })()}

                  {/* Multi-turn Context & Clinical Tool Badges */}
                  {(msg.contextMeta?.was_rewritten ||
                    (!msg.trace?.length && msg.toolCalls && msg.toolCalls.length > 0)) && (
                    <div className="mb-3 flex flex-wrap gap-1.5 text-[11px]">
                      {msg.contextMeta?.was_rewritten && (
                        <span className="rounded-full bg-scira-sidebar px-2.5 py-0.5 text-scira-muted dark:bg-white/[0.07] dark:text-stone-300">
                          已结合上文追问改写：{msg.contextMeta.resolved_query}
                        </span>
                      )}
                      {msg.toolCalls?.map((tc, i) => (
                        <span
                          key={i}
                          className="rounded-full bg-scira-amberBg px-2.5 py-0.5 font-medium text-scira-amberText dark:bg-amber-500/20 dark:text-amber-300"
                        >
                          {tc.summary}
                        </span>
                      ))}
                    </div>
                  )}

                  {/* Collapsible Query Plan */}
                  {msg.plan && (
                    <div className="mb-4 rounded-xl border border-scira-border/80 bg-scira-bg dark:border-scira-darkBorder dark:bg-scira-darkBg">
                      <button
                        onClick={() =>
                          setExpandedPlans((prev) => ({ ...prev, [msg.id]: !planOpen }))
                        }
                        className="flex w-full items-center justify-between px-3.5 py-2 text-xs text-scira-muted dark:text-stone-300"
                      >
                        <span className="flex items-center gap-1.5 font-medium">
                          {planOpen ? (
                            <ChevronDown className="h-3.5 w-3.5" />
                          ) : (
                            <ChevronRight className="h-3.5 w-3.5" />
                          )}
                          检索式：
                          <span className="font-mono text-scira-ink dark:text-white">
                            {msg.plan.english_query}
                          </span>
                        </span>
                        <span className="font-mono text-[11px]">
                          {msg.citations.length} sources
                        </span>
                      </button>
                      {planOpen && (
                        <div className="space-y-1.5 border-t border-scira-border/70 px-3.5 py-2.5 text-[11px] text-scira-muted dark:border-scira-darkBorder dark:text-stone-400">
                          {msg.plan.mesh_terms.length > 0 && (
                            <div>
                              <span className="font-medium text-scira-ink dark:text-stone-200">
                                MeSH：
                              </span>
                              {msg.plan.mesh_terms.join(" · ")}
                            </div>
                          )}
                          {msg.plan.pubmed_boolean_query && (
                            <div className="break-all font-mono text-[10px]">
                              {msg.plan.pubmed_boolean_query}
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  )}

                  {/* 3-Tab Research Panel: Sources | MeSH Graph | Distribution */}
                  <EvidenceVisualPanel
                    queryLabel={msg.plan?.english_query || "临床问题"}
                    citations={msg.citations}
                    onSelectCitation={onSelectCitation}
                  />

                  {/* Answer Body */}
                  {msg.content && (
                    <MarkdownWithCitations
                      content={msg.content}
                      citations={msg.citations}
                      onClickCitation={onSelectCitation}
                    />
                  )}

                  {/* Footer Verification & RIS Export */}
                  {!msg.isStreaming && (msg.verification || msg.citations.length > 0) && (
                    <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-scira-border/70 pt-3 text-[11px] dark:border-scira-darkBorder">
                      {msg.verification && (
                        <span
                          className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 font-medium ${
                            msg.verification.is_clean
                              ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300"
                              : "bg-amber-50 text-amber-700 dark:bg-amber-500/15 dark:text-amber-300"
                          }`}
                        >
                          <ShieldCheck className="h-3.5 w-3.5" />
                          {msg.verification.is_clean
                            ? `PMID 引用核验通过 (${msg.verification.valid_pmids.length} 篇真实溯源)`
                            : `发现 ${msg.verification.hallucinated_pmids.length} 个未匹配引用`}
                        </span>
                      )}
                      {msg.citations.length > 0 && (
                        <button
                          onClick={() =>
                            downloadRis(msg.citations.map((h) => h.article.pmid))
                          }
                          className="inline-flex items-center gap-1 rounded-full border border-scira-border px-2.5 py-1 text-scira-muted transition hover:text-scira-ink dark:border-scira-darkBorder dark:text-stone-300"
                        >
                          <Download className="h-3 w-3" />
                          导出 EndNote (.ris)
                        </button>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
            <div ref={bottomRef} />
          </div>
        )}
      </div>

      {messages.length > 0 && (
        <div className="border-t border-scira-border/70 bg-scira-bg/95 px-6 py-3 backdrop-blur-sm dark:border-scira-darkBorder dark:bg-scira-darkBg/95">
          {renderSciraComposer(false)}
        </div>
      )}
    </div>
  );
}
