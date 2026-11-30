export type EvidenceLevel =
  | "guideline"
  | "meta_analysis"
  | "rct"
  | "observational"
  | "review"
  | "case_report"
  | "other";

export type JournalTier = "top_general" | "top_specialty" | "standard";

export interface PubMedArticle {
  pmid: string;
  doi?: string | null;
  title: string;
  abstract: string;
  journal: string;
  journal_iso: string;
  pub_year?: number | null;
  pub_date?: string | null;
  authors: string[];
  pub_types: string[];
  mesh_terms: string[];
  keywords: string[];
  language: string;
  evidence_level: EvidenceLevel;
  journal_tier: JournalTier;
  is_retracted: boolean;
  is_animal_only: boolean;
  source: string;
  raw_url: string;
}

export interface ScoreBreakdown {
  bm25_rank?: number | null;
  vector_rank?: number | null;
  rrf_score: number;
  rerank_score?: number | null;
  evidence_multiplier: number;
  recency_multiplier: number;
  journal_multiplier: number;
  final_score: number;
}

export interface RetrievedHit {
  citation_id: number;
  article: PubMedArticle;
  score: ScoreBreakdown;
}

export interface SearchFilters {
  year_gte?: number | null;
  year_lte?: number | null;
  evidence_levels?: EvidenceLevel[];
  journals?: string[];
  include_retracted?: boolean;
  humans_only?: boolean;
}

export interface SearchQueryPlan {
  original_query: string;
  english_query: string;
  bm25_terms: string[];
  mesh_terms: string[];
  pubmed_boolean_query: string;
  pico: Record<string, string>;
  filters: SearchFilters;
  planner_mode: string;
}

export interface CitationVerification {
  valid_pmids: string[];
  hallucinated_pmids: string[];
  is_clean: boolean;
  synthesis_mode?: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  module: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface UserRecord {
  id: string;
  email: string;
  display_name: string;
  role: "user" | "admin" | string;
  specialty: string;
  is_active: boolean;
  created_at: string;
  last_login_at?: string | null;
}

export interface UserAdminSummary extends UserRecord {
  conversation_count: number;
  memory_count: number;
  bookmark_count: number;
}

export interface MemoryRecord {
  id: string;
  user_id: string;
  category: string;
  content: string;
  source: "explicit" | "auto" | string;
  created_at: string;
  updated_at: string;
}

export interface AgentContextMeta {
  history_turns: number;
  memories_count: number;
  was_rewritten: boolean;
  resolved_query: string;
}

export interface AgentToolCall {
  tool: string;
  plugin_id?: string;
  status?: "running" | "ok" | "error" | "skipped" | string;
  summary: string;
  duration_ms?: number;
}

export interface AgentLoadedSkill {
  skill_id: string;
  name: string;
  description?: string;
  tags?: string[];
}

export interface AgentTraceItem {
  id: string;
  kind: "thinking" | "skill" | "tool";
  title: string;
  detail?: string;
  status: "running" | "ok" | "error";
  duration_ms?: number;
}

export interface PluginToolSpec {
  name: string;
  plugin_id: string;
  title: string;
  description: string;
  enabled: boolean;
}

export interface PluginInfo {
  id: string;
  name: string;
  version: string;
  description: string;
  category: string;
  source: string;
  enabled: boolean;
  tools: PluginToolSpec[];
}

export interface SkillInfo {
  id: string;
  name: string;
  description: string;
  triggers: string[];
  tags: string[];
  source: string;
  enabled: boolean;
  path: string;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  plan?: SearchQueryPlan | null;
  citations: RetrievedHit[];
  verification?: CitationVerification | null;
  synthesis_mode?: string | null;
  created_at: string;
  isStreaming?: boolean;
  statusMessage?: string;
  contextMeta?: AgentContextMeta | null;
  toolCalls?: AgentToolCall[];
  loadedSkills?: AgentLoadedSkill[];
  loaded_skills?: AgentLoadedSkill[];
  trace?: AgentTraceItem[];
}

export interface ScheduledJobRecord {
  id: string;
  user_id: string;
  name: string;
  job_type: "epub_radar" | "topic_digest" | string;
  topic: string;
  interval_minutes: number;
  enabled: boolean;
  last_run_at?: string | null;
  next_run_at?: string | null;
  last_status?: string | null;
  created_at: string;
  updated_at: string;
}

export interface JobRunRecord {
  id: string;
  job_id: string;
  user_id: string;
  status: string;
  summary: string;
  report_markdown: string;
  item_count: number;
  started_at: string;
  finished_at: string;
}

export interface MCPServerConfig {
  name: string;
  transport: string;
  url: string;
  enabled: boolean;
  source: string;
  status: string;
  tool_count: number;
  error: string;
}

export interface KnowledgeDocRecord {
  id: string;
  user_id: string;
  scope: "user" | "team" | string;
  title: string;
  filename: string;
  source_type: string;
  chunk_count: number;
  char_count: number;
  created_at: string;
}

export interface BotResponse {
  conversation_id: string;
  query: string;
  answer_markdown: string;
  card_markdown: string;
  citations_count: number;
  pmids: string[];
  workbench_url: string;
}

export interface ConversationDetail {
  conversation: ConversationSummary;
  messages: ChatMessage[];
}

export interface BookmarkRecord {
  pmid: string;
  note: string;
  tags: string[];
  saved_at: string;
}

export interface EnrichedBookmark {
  bookmark: BookmarkRecord;
  article?: PubMedArticle | null;
}

export interface HealthStatus {
  status: string;
  version: string;
  storage_backend: string;
  corpus_size: number;
  guideline_count: number;
  epub_count: number;
  bookmark_count: number;
  memory_count?: number;
  llm_planner_enabled: boolean;
  vector_enabled: boolean;
  rerank_enabled: boolean;
  plugin_count?: number;
  skill_count?: number;
}

export type ActiveModule =
  | "qa"
  | "library"
  | "citations"
  | "biostats"
  | "epub"
  | "jobs"
  | "knowledge"
  | "bookmarks"
  | "memory";

export const EVIDENCE_LABEL_MAP: Record<EvidenceLevel, { label: string; badge: string }> = {
  guideline: { label: "临床指南", badge: "bg-emerald-50 text-emerald-700 border-emerald-200" },
  meta_analysis: { label: "Meta / 系统评价", badge: "bg-blue-50 text-blue-700 border-blue-200" },
  rct: { label: "RCT", badge: "bg-indigo-50 text-indigo-700 border-indigo-200" },
  observational: { label: "队列 / 观察", badge: "bg-amber-50 text-amber-700 border-amber-200" },
  review: { label: "综述", badge: "bg-slate-100 text-slate-700 border-slate-200" },
  case_report: { label: "病例报告", badge: "bg-stone-100 text-stone-600 border-stone-200" },
  other: { label: "临床研究", badge: "bg-slate-100 text-slate-600 border-slate-200" },
};

export const JOURNAL_TIER_LABEL: Record<JournalTier, string | null> = {
  top_general: "综合顶刊",
  top_specialty: "专科一区",
  standard: null,
};
