"use client";

import {
  BarChart3,
  BookOpen,
  Bookmark,
  Bot,
  Brain,
  Clock,
  LogOut,
  Moon,
  Newspaper,
  PanelLeft,
  Plus,
  Quote,
  Search,
  Sparkles,
  Sun,
  Trash2,
} from "lucide-react";
import type {
  ActiveModule,
  ConversationSummary,
  HealthStatus,
  UserRecord,
} from "@/lib/types";

interface SidebarProps {
  activeModule: ActiveModule;
  onSelectModule: (m: ActiveModule) => void;
  conversations: ConversationSummary[];
  activeConversationId: string | null;
  onSelectConversation: (id: string) => void;
  onNewChat: () => void;
  onDeleteConversation: (id: string) => void;
  health: HealthStatus | null;
  isDark: boolean;
  onToggleTheme: (dark: boolean) => void;
  user: UserRecord | null;
  onOpenAuth: () => void;
  onLogout: () => void;
}

export function Sidebar({
  activeModule,
  onSelectModule,
  conversations,
  activeConversationId,
  onSelectConversation,
  onNewChat,
  onDeleteConversation,
  health,
  isDark,
  onToggleTheme,
  user,
  onOpenAuth,
  onLogout,
}: SidebarProps) {
  const navItems: {
    id: ActiveModule;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
    badge?: number;
  }[] = [
    { id: "qa", label: "循证检索", icon: Sparkles },
    { id: "library", label: "多源文献库", icon: BookOpen, badge: health?.corpus_size },
    { id: "citations", label: "引文生成器", icon: Quote },
    { id: "biostats", label: "统计与作图", icon: BarChart3 },
    { id: "epub", label: "期刊前沿 Epub", icon: Newspaper, badge: health?.epub_count },
    { id: "jobs", label: "定时任务", icon: Clock },
    { id: "knowledge", label: "知识库 & Bot", icon: Bot },
    { id: "bookmarks", label: "个人收藏", icon: Bookmark, badge: health?.bookmark_count },
    { id: "memory", label: user?.role === "admin" ? "记忆与用户管理" : "个人记忆", icon: Brain, badge: health?.memory_count },
  ];

  return (
    <aside className="flex h-screen w-[240px] shrink-0 flex-col border-r border-scira-border bg-scira-sidebar px-3 py-3 dark:border-scira-darkBorder dark:bg-scira-darkSidebar">
      {/* Top Brand Row (Exact Scira layout) */}
      <div className="mb-3 flex items-center justify-between px-1.5">
        <button
          onClick={onNewChat}
          className="flex items-center gap-2 text-[19px] font-normal tracking-tight text-scira-ink dark:text-white"
        >
          <Sparkles className="h-4 w-4 text-scira-ink dark:text-white" />
          <span>medcore</span>
        </button>
        <button
          onClick={onNewChat}
          title="回到首页"
          className="rounded-md p-1 text-scira-muted transition hover:bg-black/[0.05] dark:text-stone-400 dark:hover:bg-white/[0.06]"
        >
          <PanelLeft className="h-4 w-4" />
        </button>
      </div>

      {/* Quick Search Pill (Exact Scira style) */}
      <button
        onClick={() => onSelectModule("library")}
        className="mb-2 flex w-full items-center justify-between rounded-full bg-scira-pill/90 px-3 py-1.5 text-xs text-scira-muted transition hover:bg-scira-pill dark:bg-white/[0.07] dark:text-stone-400"
      >
        <span className="flex items-center gap-2">
          <Search className="h-3.5 w-3.5" />
          Quick Search
        </span>
        <span className="font-mono text-[10px] opacity-70">⌘K</span>
      </button>

      {/* Primary White Rounded-Full "+ New thread" Button (Exact Scira style) */}
      <button
        onClick={onNewChat}
        className="mb-3 flex w-full items-center gap-2 rounded-full border border-scira-border bg-white px-3.5 py-2 text-xs font-medium text-scira-ink shadow-[0_1px_2px_rgba(0,0,0,0.03)] transition hover:bg-[#FDFCFB] dark:border-scira-darkBorder dark:bg-scira-darkCard dark:text-white"
      >
        <Plus className="h-3.5 w-3.5" />
        New thread
      </button>

      {/* Clean Single-Line Nav List */}
      <nav className="space-y-0.5">
        {navItems.map((item) => {
          const Icon = item.icon;
          const active = activeModule === item.id;
          return (
            <button
              key={item.id}
              onClick={() => onSelectModule(item.id)}
              className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-[13px] transition ${
                active
                  ? "bg-black/[0.06] font-medium text-scira-ink dark:bg-white/[0.09] dark:text-white"
                  : "text-[#45433F] hover:bg-black/[0.04] dark:text-stone-400 dark:hover:bg-white/[0.05]"
              }`}
            >
              <span className="flex items-center gap-2.5">
                <Icon className="h-4 w-4 opacity-75" />
                {item.label}
              </span>
              {item.badge !== undefined && item.badge > 0 && (
                <span className="font-mono text-[11px] text-scira-muted dark:text-stone-500">
                  {item.badge}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      {/* Recent Threads */}
      <div className="mt-4 flex min-h-0 flex-1 flex-col border-t border-scira-border/80 pt-3 dark:border-scira-darkBorder">
        <div className="mb-1.5 px-2.5 text-[11px] font-medium text-scira-muted dark:text-stone-500">
          历史检索 ({conversations.length})
        </div>
        <div className="flex-1 space-y-0.5 overflow-y-auto pr-0.5">
          {conversations.map((conv) => {
            const selected = activeModule === "qa" && activeConversationId === conv.id;
            return (
              <div
                key={conv.id}
                className={`group flex items-center justify-between rounded-lg px-2.5 py-1.5 text-xs transition ${
                  selected
                    ? "bg-black/[0.06] font-medium text-scira-ink dark:bg-white/[0.08] dark:text-white"
                    : "text-scira-muted hover:bg-black/[0.04] dark:text-stone-400 dark:hover:bg-white/[0.04]"
                }`}
              >
                <button
                  onClick={() => onSelectConversation(conv.id)}
                  className="min-w-0 flex-1 truncate text-left"
                  title={conv.title}
                >
                  {conv.title}
                </button>
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    onDeleteConversation(conv.id);
                  }}
                  title="删除"
                  className="ml-1 hidden rounded p-0.5 text-stone-400 hover:text-red-500 group-hover:block"
                >
                  <Trash2 className="h-3 w-3" />
                </button>
              </div>
            );
          })}
        </div>
      </div>

      {/* Bottom Theme Pill Toggle & Espresso Status Card (Exact Scira signature) */}
      <div className="mt-3 space-y-3 pt-2">
        {/* Segmented Light/Dark Pill */}
        <div className="inline-flex items-center rounded-full bg-scira-pill p-1 dark:bg-white/[0.08]">
          <button
            onClick={() => onToggleTheme(false)}
            title="亮色模式"
            className={`flex h-7 w-7 items-center justify-center rounded-full transition ${
              !isDark
                ? "bg-white text-scira-ink shadow-sm"
                : "text-stone-400 hover:text-white"
            }`}
          >
            <Sun className="h-3.5 w-3.5" />
          </button>
          <button
            onClick={() => onToggleTheme(true)}
            title="深色模式"
            className={`flex h-7 w-7 items-center justify-center rounded-full transition ${
              isDark
                ? "bg-scira-darkCard text-white shadow-sm"
                : "text-scira-muted hover:text-scira-ink"
            }`}
          >
            <Moon className="h-3.5 w-3.5" />
          </button>
        </div>

        {/* Bottom Warm Card — Exact Scira Sign In / Logged-In User Card */}
        {user ? (
          <div className="rounded-2xl border border-scira-border bg-[#EAE8E3]/80 p-3 dark:border-scira-darkBorder dark:bg-scira-darkCard">
            <div className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="truncate text-xs font-medium text-scira-ink dark:text-white">
                  {user.display_name}
                </div>
                <div className="truncate text-[10px] text-scira-muted dark:text-stone-400">
                  {user.specialty || user.email}
                </div>
              </div>
              <button
                onClick={onLogout}
                title="退出登录"
                className="rounded-lg p-1.5 text-scira-muted transition hover:bg-black/[0.06] hover:text-scira-ink dark:text-stone-400 dark:hover:text-white"
              >
                <LogOut className="h-3.5 w-3.5" />
              </button>
            </div>
            <button
              onClick={() => onSelectModule("memory")}
              className="mt-2.5 w-full rounded-full bg-scira-espresso py-1.5 text-xs font-medium text-white transition hover:bg-scira-espressoHover"
            >
              {user.role === "admin" ? "记忆与用户管理" : "管理我的记忆"}
            </button>
          </div>
        ) : (
          <div className="rounded-2xl border border-scira-border bg-[#EAE8E3]/80 p-3 dark:border-scira-darkBorder dark:bg-scira-darkCard">
            <div className="text-xs font-medium text-scira-ink dark:text-white">
              Sign in to save threads
            </div>
            <p className="mt-0.5 text-[11px] leading-relaxed text-scira-muted dark:text-stone-400">
              登录后开启独立会话历史、专属长期记忆与个人文献收藏。
            </p>
            <button
              onClick={onOpenAuth}
              className="mt-2.5 w-full rounded-full bg-scira-espresso py-1.5 text-xs font-medium text-white transition hover:bg-scira-espressoHover"
            >
              Sign in
            </button>
          </div>
        )}
      </div>
    </aside>
  );
}
