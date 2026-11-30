"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  deleteConversation,
  downloadRis,
  fetchBookmarks,
  fetchConversationDetail,
  fetchConversations,
  fetchHealth,
  fetchMe,
  fetchPlugins,
  fetchSkills,
  logoutUser,
  reloadSkills,
  removeBookmark,
  saveBookmark,
  streamClinicalChat,
  togglePlugin,
  toggleSkill,
} from "@/lib/api";
import type {
  ActiveModule,
  AgentTraceItem,
  ChatMessage,
  ConversationSummary,
  EnrichedBookmark,
  HealthStatus,
  PluginInfo,
  PubMedArticle,
  RetrievedHit,
  ScoreBreakdown,
  SearchFilters,
  SkillInfo,
  UserRecord,
} from "@/lib/types";
import { Sidebar } from "@/components/Sidebar";
import { ChatWorkbench } from "@/components/ChatWorkbench";
import { LibraryView } from "@/components/LibraryView";
import { EpubRadarView } from "@/components/EpubRadarView";
import { JobsView } from "@/components/JobsView";
import { KnowledgeAndChannelsView } from "@/components/KnowledgeAndChannelsView";
import { BookmarksView } from "@/components/BookmarksView";
import { EvidenceDrawer } from "@/components/EvidenceDrawer";
import { AuthModal } from "@/components/AuthModal";
import { MemoryAndUsersView } from "@/components/MemoryAndUsersView";
import { CitationGeneratorView } from "@/components/CitationGeneratorView";
import { BiostatsLabView } from "@/components/BiostatsLabView";

export default function MedCoreWorkbenchPage() {
  const [isDark, setIsDark] = useState(false);
  const [user, setUser] = useState<UserRecord | null>(null);
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [activeModule, setActiveModule] = useState<ActiveModule>("qa");
  const [health, setHealth] = useState<HealthStatus | null>(null);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", isDark);
  }, [isDark]);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);

  const [bookmarks, setBookmarks] = useState<EnrichedBookmark[]>([]);
  const [plugins, setPlugins] = useState<PluginInfo[]>([]);
  const [skills, setSkills] = useState<SkillInfo[]>([]);
  const [drawerArticle, setDrawerArticle] = useState<PubMedArticle | null>(null);
  const [drawerScore, setDrawerScore] = useState<ScoreBreakdown | null>(null);
  const [drawerCitationId, setDrawerCitationId] = useState<number | null>(null);

  const bookmarkedPmids = useMemo(
    () => new Set(bookmarks.map((b) => b.bookmark.pmid)),
    [bookmarks]
  );

  const refreshGlobalState = useCallback(async () => {
    try {
      const [me, h, convs, bms, plgs, sks] = await Promise.all([
        fetchMe(),
        fetchHealth(),
        fetchConversations(),
        fetchBookmarks(),
        fetchPlugins().catch(() => []),
        fetchSkills().catch(() => []),
      ]);
      setUser(me);
      setHealth(h);
      setConversations(convs);
      setBookmarks(bms);
      setPlugins(plgs);
      setSkills(sks);
    } catch {
      // Backend might still be starting up
    }
  }, []);

  useEffect(() => {
    void refreshGlobalState();
  }, [refreshGlobalState]);

  const handleSelectConversation = async (id: string) => {
    setActiveModule("qa");
    setActiveConversationId(id);
    try {
      const detail = await fetchConversationDetail(id);
      setMessages(
        detail.messages.map((m) => ({
          ...m,
          loadedSkills: m.loadedSkills || m.loaded_skills || [],
        }))
      );
    } catch {
      // ignore
    }
  };

  const handleNewChat = () => {
    setActiveModule("qa");
    setActiveConversationId(null);
    setMessages([]);
    setDrawerArticle(null);
  };

  const handleDeleteConversation = async (id: string) => {
    await deleteConversation(id);
    if (activeConversationId === id) {
      setActiveConversationId(null);
      setMessages([]);
    }
    void refreshGlobalState();
  };

  const handleSendQuery = async (
    query: string,
    options: { liveBackfill: boolean; filters: SearchFilters }
  ) => {
    const tempUserId = `u-${Date.now()}`;
    const tempAssistantId = `a-${Date.now()}`;
    const now = new Date().toISOString();

    setMessages((prev) => [
      ...prev,
      {
        id: tempUserId,
        conversation_id: activeConversationId || "pending",
        role: "user",
        content: query,
        citations: [],
        created_at: now,
      },
      {
        id: tempAssistantId,
        conversation_id: activeConversationId || "pending",
        role: "assistant",
        content: "",
        citations: [],
        created_at: now,
        isStreaming: true,
        statusMessage: "正在连接 MedCore 循证检索引擎...",
      },
    ]);
    setIsStreaming(true);

    let resolvedConvId = activeConversationId;

    await streamClinicalChat(
      {
        query,
        conversation_id: activeConversationId,
        top_k: 8,
        filters: options.filters,
        live_backfill: options.liveBackfill,
      },
      {
        onConversation: (data) => {
          resolvedConvId = data.conversation_id;
          setActiveConversationId(data.conversation_id);
        },
        onStatus: (data) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === tempAssistantId ? { ...m, statusMessage: data.message } : m
            )
          );
        },
        onContext: (contextMeta) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === tempAssistantId ? { ...m, contextMeta } : m
            )
          );
        },
        onThinking: (data) => {
          const item: AgentTraceItem = {
            id: `think-${data.step}-${Date.now()}`,
            kind: "thinking",
            title: "上下文推理",
            detail: data.message,
            status: "ok",
          };
          setMessages((prev) =>
            prev.map((m) =>
              m.id === tempAssistantId ? { ...m, trace: [...(m.trace || []), item] } : m
            )
          );
        },
        onSkillLoaded: (skill) => {
          const item: AgentTraceItem = {
            id: `skill-${skill.skill_id}`,
            kind: "skill",
            title: `已加载 Skill：${skill.name}`,
            detail: skill.description,
            status: "ok",
          };
          setMessages((prev) =>
            prev.map((m) =>
              m.id === tempAssistantId
                ? {
                    ...m,
                    loadedSkills: [...(m.loadedSkills || []), skill],
                    trace: [...(m.trace || []), item],
                  }
                : m
            )
          );
        },
        onToolCall: (toolCall) => {
          const item: AgentTraceItem = {
            id: `tool-${toolCall.tool}`,
            kind: "tool",
            title: toolCall.tool,
            detail: toolCall.summary,
            status: toolCall.status === "running" ? "running" : toolCall.status === "error" ? "error" : "ok",
            duration_ms: toolCall.duration_ms,
          };
          setMessages((prev) =>
            prev.map((m) => {
              if (m.id !== tempAssistantId) return m;
              const existingTrace = m.trace || [];
              const idx = existingTrace.findIndex((t) => t.id === item.id);
              const nextTrace =
                idx >= 0
                  ? existingTrace.map((t, i) => (i === idx ? item : t))
                  : [...existingTrace, item];
              return {
                ...m,
                toolCalls: [...(m.toolCalls || []), toolCall],
                trace: nextTrace,
              };
            })
          );
        },
        onToolResult: (toolResult) => {
          const itemId = `tool-${toolResult.tool}`;
          setMessages((prev) =>
            prev.map((m) => {
              if (m.id !== tempAssistantId) return m;
              const existingTrace = m.trace || [];
              const idx = existingTrace.findIndex((t) => t.id === itemId);
              const updated: AgentTraceItem = {
                id: itemId,
                kind: "tool",
                title: toolResult.tool,
                detail: toolResult.summary,
                status: toolResult.status === "error" ? "error" : "ok",
                duration_ms: toolResult.duration_ms,
              };
              const nextTrace =
                idx >= 0
                  ? existingTrace.map((t, i) => (i === idx ? updated : t))
                  : [...existingTrace, updated];
              return { ...m, trace: nextTrace };
            })
          );
        },
        onPlan: (plan) => {
          setMessages((prev) =>
            prev.map((m) => (m.id === tempAssistantId ? { ...m, plan } : m))
          );
        },
        onCitations: (data) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === tempAssistantId ? { ...m, citations: data.hits } : m
            )
          );
        },
        onDelta: (text) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === tempAssistantId ? { ...m, content: m.content + text } : m
            )
          );
        },
        onVerified: (verification) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === tempAssistantId
                ? { ...m, verification, synthesis_mode: verification.synthesis_mode }
                : m
            )
          );
        },
        onDone: (data) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === tempAssistantId
                ? {
                    ...m,
                    id: data.message_id,
                    conversation_id: data.conversation_id,
                    isStreaming: false,
                    statusMessage: undefined,
                  }
                : m
            )
          );
          if (resolvedConvId) setActiveConversationId(resolvedConvId);
          setIsStreaming(false);
          void refreshGlobalState();
        },
        onError: (message) => {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === tempAssistantId
                ? {
                    ...m,
                    content: `检索或生成异常：${message}`,
                    isStreaming: false,
                    statusMessage: undefined,
                  }
                : m
            )
          );
          setIsStreaming(false);
        },
      }
    );
  };

  const handleOpenCitation = (hit: RetrievedHit) => {
    setDrawerArticle(hit.article);
    setDrawerScore(hit.score);
    setDrawerCitationId(hit.citation_id);
  };

  const handleOpenArticle = (article: PubMedArticle) => {
    setDrawerArticle(article);
    setDrawerScore(null);
    setDrawerCitationId(null);
  };

  const handleToggleBookmark = async (article: PubMedArticle) => {
    if (bookmarkedPmids.has(article.pmid)) {
      await removeBookmark(article.pmid);
    } else {
      await saveBookmark(article.pmid, "", [article.evidence_level]);
    }
    void refreshGlobalState();
  };

  const handleRemoveBookmark = async (pmid: string) => {
    await removeBookmark(pmid);
    void refreshGlobalState();
  };

  const handleTogglePlugin = async (pluginId: string, enabled: boolean) => {
    const updated = await togglePlugin(pluginId, enabled);
    setPlugins((prev) => prev.map((p) => (p.id === pluginId ? updated : p)));
  };

  const handleToggleSkill = async (skillId: string, enabled: boolean) => {
    const updated = await toggleSkill(skillId, enabled);
    setSkills((prev) => prev.map((s) => (s.id === skillId ? updated : s)));
  };

  const handleReloadSkills = async () => {
    const reloaded = await reloadSkills();
    setSkills(reloaded);
  };

  const handleLogout = async () => {
    await logoutUser();
    setUser(null);
    setActiveConversationId(null);
    setMessages([]);
    setDrawerArticle(null);
    void refreshGlobalState();
  };

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-scira-bg dark:bg-scira-darkBg">
      <Sidebar
        activeModule={activeModule}
        onSelectModule={(m) => {
          setActiveModule(m);
          setDrawerArticle(null);
        }}
        conversations={conversations}
        activeConversationId={activeConversationId}
        onSelectConversation={handleSelectConversation}
        onNewChat={handleNewChat}
        onDeleteConversation={handleDeleteConversation}
        health={health}
        isDark={isDark}
        onToggleTheme={(dark) => setIsDark(dark)}
        user={user}
        onOpenAuth={() => setAuthModalOpen(true)}
        onLogout={() => void handleLogout()}
      />

      {activeModule === "qa" && (
        <ChatWorkbench
          messages={messages}
          activeConversationId={activeConversationId}
          isStreaming={isStreaming}
          plugins={plugins}
          skills={skills}
          onTogglePlugin={(id, enabled) => void handleTogglePlugin(id, enabled)}
          onToggleSkill={(id, enabled) => void handleToggleSkill(id, enabled)}
          onReloadSkills={() => void handleReloadSkills()}
          onSend={handleSendQuery}
          onSelectCitation={handleOpenCitation}
          onOpenLibrary={() => {
            setActiveModule("library");
            setDrawerArticle(null);
          }}
        />
      )}

      {activeModule === "library" && (
        <LibraryView
          bookmarkedPmids={bookmarkedPmids}
          onSelectArticle={handleOpenArticle}
          onToggleBookmark={handleToggleBookmark}
          onCorpusChanged={() => void refreshGlobalState()}
        />
      )}

      {activeModule === "citations" && <CitationGeneratorView />}

      {activeModule === "biostats" && <BiostatsLabView />}

      {activeModule === "epub" && (
        <EpubRadarView
          onSelectArticle={handleOpenArticle}
          onCorpusChanged={() => void refreshGlobalState()}
        />
      )}

      {activeModule === "jobs" && <JobsView />}

      {activeModule === "knowledge" && <KnowledgeAndChannelsView />}

      {activeModule === "bookmarks" && (
        <BookmarksView
          bookmarks={bookmarks}
          onSelectArticle={handleOpenArticle}
          onRemoveBookmark={handleRemoveBookmark}
        />
      )}

      {activeModule === "memory" && (
        <MemoryAndUsersView
          user={user}
          onOpenAuth={() => setAuthModalOpen(true)}
          onUserUpdated={(u) => setUser(u)}
          onDataChanged={() => void refreshGlobalState()}
        />
      )}

      <EvidenceDrawer
        article={drawerArticle}
        score={drawerScore}
        citationId={drawerCitationId}
        isBookmarked={drawerArticle ? bookmarkedPmids.has(drawerArticle.pmid) : false}
        onToggleBookmark={handleToggleBookmark}
        onExportRis={(pmid) => void downloadRis([pmid])}
        onClose={() => setDrawerArticle(null)}
      />

      <AuthModal
        open={authModalOpen}
        onClose={() => setAuthModalOpen(false)}
        onSuccess={(loggedUser) => {
          setUser(loggedUser);
          setActiveConversationId(null);
          setMessages([]);
          void refreshGlobalState();
        }}
      />
    </div>
  );
}
