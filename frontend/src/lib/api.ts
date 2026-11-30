import type {
  AgentContextMeta,
  AgentLoadedSkill,
  AgentToolCall,
  BotResponse,
  CitationVerification,
  ConversationDetail,
  ConversationSummary,
  EnrichedBookmark,
  HealthStatus,
  JobRunRecord,
  KnowledgeDocRecord,
  MCPServerConfig,
  MemoryRecord,
  PluginInfo,
  PubMedArticle,
  RetrievedHit,
  ScheduledJobRecord,
  SearchFilters,
  SearchQueryPlan,
  SkillInfo,
  UserAdminSummary,
  UserRecord,
} from "./types";

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:8000";
const TOKEN_KEY = "medcore_session_token";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) window.localStorage.setItem(TOKEN_KEY, token);
  else window.localStorage.removeItem(TOKEN_KEY);
}

function authHeaders(extra?: HeadersInit): Record<string, string> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const token = getStoredToken();
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  if (extra && typeof extra === "object" && !Array.isArray(extra)) {
    Object.assign(headers, extra);
  }
  return headers;
}

async function jsonFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: authHeaders(init?.headers),
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const errJson = await res.json();
      if (errJson?.detail) detail = String(errJson.detail);
    } catch {
      // ignore
    }
    throw new Error(detail || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

// --- Auth & User Management ---

export async function registerUser(payload: {
  email: string;
  password: string;
  display_name: string;
  specialty: string;
}): Promise<{ token: string; user: UserRecord }> {
  const res = await jsonFetch<{ token: string; user: UserRecord }>("/v1/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  setStoredToken(res.token);
  return res;
}

export async function loginUser(payload: {
  email: string;
  password: string;
}): Promise<{ token: string; user: UserRecord }> {
  const res = await jsonFetch<{ token: string; user: UserRecord }>("/v1/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  setStoredToken(res.token);
  return res;
}

export async function logoutUser(): Promise<void> {
  try {
    await jsonFetch("/v1/auth/logout", { method: "POST" });
  } finally {
    setStoredToken(null);
  }
}

export async function fetchMe(): Promise<UserRecord | null> {
  if (!getStoredToken()) return null;
  try {
    return await jsonFetch<UserRecord>("/v1/auth/me");
  } catch {
    setStoredToken(null);
    return null;
  }
}

export async function updateMe(payload: {
  display_name?: string;
  specialty?: string;
}): Promise<UserRecord> {
  return jsonFetch<UserRecord>("/v1/auth/me", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function fetchAdminUsers(): Promise<UserAdminSummary[]> {
  return jsonFetch<UserAdminSummary[]>("/v1/admin/users");
}

export async function toggleAdminUser(userId: string, isActive: boolean): Promise<UserRecord> {
  return jsonFetch<UserRecord>(`/v1/admin/users/${userId}`, {
    method: "PATCH",
    body: JSON.stringify({ is_active: isActive }),
  });
}

// --- Memories ---

export async function fetchMemories(): Promise<MemoryRecord[]> {
  if (!getStoredToken()) return [];
  return jsonFetch<MemoryRecord[]>("/v1/memories");
}

export async function createMemory(content: string, category = "preference"): Promise<MemoryRecord> {
  return jsonFetch<MemoryRecord>("/v1/memories", {
    method: "POST",
    body: JSON.stringify({ content, category }),
  });
}

export async function deleteMemory(memoryId: string): Promise<void> {
  await jsonFetch(`/v1/memories/${memoryId}`, { method: "DELETE" });
}

// --- Core Workbench ---

export async function fetchHealth(): Promise<HealthStatus> {
  return jsonFetch<HealthStatus>("/health");
}

// --- Agent Harness: Plugins & Skills ---

export async function fetchPlugins(): Promise<PluginInfo[]> {
  return jsonFetch<PluginInfo[]>("/v1/plugins");
}

export async function togglePlugin(pluginId: string, enabled: boolean): Promise<PluginInfo> {
  return jsonFetch<PluginInfo>(`/v1/plugins/${pluginId}`, {
    method: "PATCH",
    body: JSON.stringify({ enabled }),
  });
}

export async function fetchSkills(): Promise<SkillInfo[]> {
  return jsonFetch<SkillInfo[]>("/v1/skills");
}

export async function toggleSkill(skillId: string, enabled: boolean): Promise<SkillInfo> {
  return jsonFetch<SkillInfo>(`/v1/skills/${skillId}`, {
    method: "PATCH",
    body: JSON.stringify({ enabled }),
  });
}

export async function reloadSkills(): Promise<SkillInfo[]> {
  return jsonFetch<SkillInfo[]>("/v1/skills/reload", { method: "POST" });
}

export async function fetchMCPServers(): Promise<MCPServerConfig[]> {
  return jsonFetch<MCPServerConfig[]>("/v1/mcp/servers");
}

export async function reloadMCPServers(): Promise<MCPServerConfig[]> {
  return jsonFetch<MCPServerConfig[]>("/v1/mcp/reload", { method: "POST" });
}

// --- Scheduled & Async Jobs ---

export async function fetchJobs(): Promise<ScheduledJobRecord[]> {
  return jsonFetch<ScheduledJobRecord[]>("/v1/jobs");
}

export async function createJob(payload: {
  name: string;
  topic: string;
  job_type: "epub_radar" | "topic_digest";
  interval_minutes: number;
}): Promise<ScheduledJobRecord> {
  return jsonFetch<ScheduledJobRecord>("/v1/jobs", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function toggleJob(jobId: string, enabled: boolean): Promise<ScheduledJobRecord> {
  return jsonFetch<ScheduledJobRecord>(`/v1/jobs/${jobId}`, {
    method: "PATCH",
    body: JSON.stringify({ enabled }),
  });
}

export async function deleteJob(jobId: string): Promise<void> {
  await jsonFetch(`/v1/jobs/${jobId}`, { method: "DELETE" });
}

export async function runJobNow(jobId: string): Promise<JobRunRecord> {
  return jsonFetch<JobRunRecord>(`/v1/jobs/${jobId}/run`, { method: "POST" });
}

export async function fetchJobRuns(jobId: string): Promise<JobRunRecord[]> {
  return jsonFetch<JobRunRecord[]>(`/v1/jobs/${jobId}/runs`);
}

// --- Phase 3: Private Knowledge Base & Bot Channels ---

export async function fetchKnowledgeDocs(): Promise<KnowledgeDocRecord[]> {
  return jsonFetch<KnowledgeDocRecord[]>("/v1/knowledge/docs");
}

export async function ingestKnowledgeDoc(payload: {
  title: string;
  content?: string;
  filename?: string;
  content_base64?: string;
  scope?: "user" | "team";
}): Promise<KnowledgeDocRecord> {
  return jsonFetch<KnowledgeDocRecord>("/v1/knowledge/docs", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function deleteKnowledgeDoc(docId: string): Promise<void> {
  await jsonFetch(`/v1/knowledge/docs/${docId}`, { method: "DELETE" });
}

export async function askMedCoreBot(text: string): Promise<BotResponse> {
  return jsonFetch<BotResponse>("/v1/channels/bot/ask", {
    method: "POST",
    body: JSON.stringify({ text, live_backfill: true }),
  });
}

export async function fetchConversations(): Promise<ConversationSummary[]> {
  return jsonFetch<ConversationSummary[]>("/v1/conversations");
}

export async function fetchConversationDetail(id: string): Promise<ConversationDetail> {
  return jsonFetch<ConversationDetail>(`/v1/conversations/${id}`);
}

export async function deleteConversation(id: string): Promise<void> {
  await jsonFetch(`/v1/conversations/${id}`, { method: "DELETE" });
}

export async function fetchArticles(params: {
  source?: string;
  evidence_level?: string;
  year_gte?: number;
  humans_only?: boolean;
  q?: string;
  limit?: number;
  offset?: number;
}): Promise<{ total: number; items: PubMedArticle[] }> {
  const sp = new URLSearchParams();
  if (params.source) sp.set("source", params.source);
  if (params.evidence_level) sp.set("evidence_level", params.evidence_level);
  if (params.year_gte) sp.set("year_gte", String(params.year_gte));
  if (params.humans_only !== undefined) sp.set("humans_only", String(params.humans_only));
  if (params.q) sp.set("q", params.q);
  sp.set("limit", String(params.limit ?? 24));
  sp.set("offset", String(params.offset ?? 0));
  return jsonFetch<{ total: number; items: PubMedArticle[] }>(`/v1/articles?${sp.toString()}`);
}

export async function ingestPubMed(term: string, retmax = 30, mindate?: string): Promise<{
  ingested_count: number;
  corpus_size: number;
  pmids: string[];
}> {
  return jsonFetch("/v1/pubmed/ingest", {
    method: "POST",
    body: JSON.stringify({ term, retmax, mindate: mindate || null }),
  });
}

export async function syncEpub(topic = "", retmax = 20): Promise<{
  ingested_count: number;
  corpus_size: number;
  pmids: string[];
}> {
  return jsonFetch("/v1/epub/sync", {
    method: "POST",
    body: JSON.stringify({ topic, retmax }),
  });
}

export async function fetchBookmarks(): Promise<EnrichedBookmark[]> {
  return jsonFetch<EnrichedBookmark[]>("/v1/bookmarks");
}

export async function saveBookmark(pmid: string, note = "", tags: string[] = []): Promise<void> {
  await jsonFetch("/v1/bookmarks", {
    method: "POST",
    body: JSON.stringify({ pmid, note, tags }),
  });
}

export async function removeBookmark(pmid: string): Promise<void> {
  await jsonFetch(`/v1/bookmarks/${pmid}`, { method: "DELETE" });
}

export async function downloadRis(pmids: string[]): Promise<void> {
  const res = await fetch(`${API_BASE}/v1/export/ris`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify({ pmids }),
  });
  if (!res.ok) throw new Error(`Export failed: ${res.status}`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "medcore-citations.ris";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export async function ingestMultiSource(payload: {
  query: string;
  sources: string[];
  per_source_limit?: number;
}): Promise<{
  query: string;
  per_source_fetched: Record<string, number>;
  deduped_ingested: number;
  corpus_size: number;
  errors: Record<string, string>;
}> {
  return jsonFetch("/v1/sources/ingest", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function formatCitations(payload: {
  identifiers?: string[];
  query?: string;
  style: string;
  limit?: number;
}): Promise<{
  style: string;
  supported_styles: string[];
  count: number;
  items: { pmid: string; doi: string; title: string; source: string; formatted: string }[];
  combined_text: string;
}> {
  return jsonFetch("/v1/citations/format", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchBiostatsSample(): Promise<{
  name: string;
  group_col: string;
  csv_text: string;
}> {
  return jsonFetch("/v1/biostats/sample");
}

export async function analyzeBiostatsCsv(payload: {
  csv_text: string;
  group_col?: string | null;
}): Promise<{
  n_total: number;
  columns: string[];
  group_col: string;
  groups: { name: string; n: number }[];
  table1: {
    variable: string;
    kind: string;
    overall: string;
    group1: string;
    group2: string;
    p_value: number;
    p_display: string;
  }[];
  forest_plot_svg: string;
  summary_zh: string;
}> {
  return jsonFetch("/v1/biostats/analyze", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getConversationDocxUrl(conversationId: string): string {
  const token = getStoredToken();
  const q = token ? `?token=${encodeURIComponent(token)}` : "";
  return `${API_BASE}/v1/conversations/${conversationId}/export/docx${q}`;
}

export function getConversationPptxUrl(conversationId: string): string {
  const token = getStoredToken();
  const q = token ? `?token=${encodeURIComponent(token)}` : "";
  return `${API_BASE}/v1/conversations/${conversationId}/export/pptx${q}`;
}

export function getConversationMarkdownUrl(conversationId: string): string {
  const token = getStoredToken();
  const q = token ? `?token=${encodeURIComponent(token)}` : "";
  return `${API_BASE}/v1/conversations/${conversationId}/export/markdown${q}`;
}

export interface ChatStreamHandlers {
  onConversation?: (data: { conversation_id: string; title: string }) => void;
  onStatus?: (data: { stage: string; message: string }) => void;
  onContext?: (data: AgentContextMeta) => void;
  onThinking?: (data: { step: string; message: string }) => void;
  onSkillLoaded?: (data: AgentLoadedSkill) => void;
  onToolCall?: (data: AgentToolCall) => void;
  onToolResult?: (data: AgentToolCall) => void;
  onPlan?: (plan: SearchQueryPlan) => void;
  onCitations?: (data: {
    hits: RetrievedHit[];
    total_candidates: number;
    live_backfill_count: number;
  }) => void;
  onDelta?: (text: string) => void;
  onVerified?: (data: CitationVerification) => void;
  onDone?: (data: { conversation_id: string; message_id: string }) => void;
  onError?: (message: string) => void;
}

export async function streamClinicalChat(
  body: {
    query: string;
    conversation_id?: string | null;
    top_k?: number;
    filters?: SearchFilters;
    live_backfill?: boolean;
    enabled_plugins?: string[];
    enabled_skills?: string[];
  },
  handlers: ChatStreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  const res = await fetch(`${API_BASE}/v1/chat/stream`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok || !res.body) {
    const errText = await res.text().catch(() => "");
    handlers.onError?.(`请求失败 (HTTP ${res.status}): ${errText}`);
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let currentEvent = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line) continue;
      if (line.startsWith("event:")) {
        currentEvent = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        const dataStr = line.slice(5).trim();
        try {
          const parsed = JSON.parse(dataStr);
          if (currentEvent === "conversation") handlers.onConversation?.(parsed);
          else if (currentEvent === "status") handlers.onStatus?.(parsed);
          else if (currentEvent === "context") handlers.onContext?.(parsed);
          else if (currentEvent === "thinking") handlers.onThinking?.(parsed);
          else if (currentEvent === "skill_loaded") handlers.onSkillLoaded?.(parsed);
          else if (currentEvent === "tool_call") handlers.onToolCall?.(parsed);
          else if (currentEvent === "tool_result") handlers.onToolResult?.(parsed);
          else if (currentEvent === "plan") handlers.onPlan?.(parsed);
          else if (currentEvent === "citations") handlers.onCitations?.(parsed);
          else if (currentEvent === "delta") handlers.onDelta?.(parsed.text || "");
          else if (currentEvent === "verified") handlers.onVerified?.(parsed);
          else if (currentEvent === "done") handlers.onDone?.(parsed);
          else if (currentEvent === "error") handlers.onError?.(parsed.message || "未知错误");
        } catch {
          // ignore partial JSON
        }
      }
    }
  }
}
