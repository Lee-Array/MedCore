from __future__ import annotations

import base64
import json
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from medcore import __version__
from medcore.agents.literature_qa import LiteratureQAAgent
from medcore.channels.bot_adapter import BotChannelAdapter, BotResponse
from medcore.channels.mcp_server import MedCoreMCPServer
from medcore.db.workspace_store import (
    BookmarkRecord,
    ConversationDetail,
    ConversationSummary,
    JobRunRecord,
    MemoryRecord,
    ScheduledJobRecord,
    UserAdminSummary,
    UserRecord,
    WorkspaceStore,
)
from medcore.harness.mcp_bridge import MCPServerConfig, build_default_mcp_bridge
from medcore.harness.types import PluginInfo
from medcore.jobs.scheduler import JobScheduler
from medcore.knowledge.store import (
    KnowledgeChunkHit,
    KnowledgeDocRecord,
    LocalKnowledgeStore,
    extract_text_from_upload,
)
from medcore.ingestion.multi_source import SUPPORTED_SOURCES, MultiSourceIngestor
from medcore.retrieval.service import create_retrieval_service
from medcore.schemas.pubmed import (
    CitationCheckResult,
    PubMedArticle,
    SearchFilters,
    SearchResponse,
)
from medcore.tools.biostats_engine import SAMPLE_SEPSIS_CSV, analyze_clinical_csv
from medcore.tools.citation_formatter import CITATION_STYLES, format_bibliography
from medcore.tools.document_exporter import export_conversation_to_docx, export_conversation_to_pptx
from medcore.tools.exporters import articles_to_ris, conversation_to_markdown

TOP_EPUB_JOURNALS_QUERY = (
    '("N Engl J Med"[Journal] OR "Lancet"[Journal] OR "JAMA"[Journal] OR "BMJ"[Journal] '
    'OR "Intensive Care Med"[Journal] OR "Crit Care Med"[Journal] '
    'OR "Am J Respir Crit Care Med"[Journal] OR "Circulation"[Journal] '
    'OR "Ann Emerg Med"[Journal]) AND pubstatusaheadofprint'
)


class RegisterRequest(BaseModel):
    email: str
    password: str = Field(..., min_length=6)
    display_name: str = ""
    specialty: str = ""


class LoginRequest(BaseModel):
    email: str
    password: str


class AuthResponse(BaseModel):
    token: str
    user: UserRecord


class UpdateProfileRequest(BaseModel):
    display_name: str | None = None
    specialty: str | None = None


class AdminToggleUserRequest(BaseModel):
    is_active: bool


class CreateMemoryRequest(BaseModel):
    content: str = Field(..., min_length=2, max_length=300)
    category: str = Field(default="preference")


class IngestRequest(BaseModel):
    term: str = Field(..., description="PubMed search term or boolean query")
    retmax: int = Field(default=30, ge=1, le=500)
    mindate: str | None = Field(default=None)
    maxdate: str | None = Field(default=None)


class IngestResponse(BaseModel):
    ingested_count: int
    corpus_size: int
    pmids: list[str]


class MultiSourceIngestRequest(BaseModel):
    query: str = Field(..., min_length=2, description="English clinical/biomedical search query")
    sources: list[str] = Field(
        default_factory=lambda: list(SUPPORTED_SOURCES),
        description="Subset of pubmed, europepmc, openalex, clinicaltrials, medrxiv",
    )
    per_source_limit: int = Field(default=15, ge=1, le=50)


class CitationFormatRequest(BaseModel):
    identifiers: list[str] = Field(
        default_factory=list,
        description="PMIDs or DOIs (one per item); if empty, uses `query` to find matching articles",
    )
    query: str = Field(default="", description="Optional clinical query when identifiers are not given")
    style: str = Field(default="vancouver", description="vancouver | ama | gbt7714 | apa | bibtex | ris")
    limit: int = Field(default=10, ge=1, le=30)


class BiostatsAnalyzeRequest(BaseModel):
    csv_text: str = Field(..., min_length=10, description="Clinical cohort CSV content with header row")
    group_col: str | None = Field(default=None, description="Optional binary grouping column name")


class SearchRequest(BaseModel):
    query: str = Field(..., description="Clinician query in Chinese or English")
    top_k: int = Field(default=10, ge=1, le=50)
    filters: SearchFilters | None = None
    live_backfill: bool = False
    backfill_limit: int = Field(default=25, ge=5, le=100)


class VerifyCitationsRequest(BaseModel):
    answer_text: str
    allowed_pmids: list[str]


class ChatStreamRequest(BaseModel):
    query: str = Field(..., min_length=1)
    conversation_id: str | None = None
    top_k: int = Field(default=8, ge=1, le=20)
    filters: SearchFilters | None = None
    live_backfill: bool = True
    enabled_plugins: list[str] | None = None
    enabled_skills: list[str] | None = None


class ToggleEnabledRequest(BaseModel):
    enabled: bool


class CreateJobRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    topic: str = Field(..., min_length=1, max_length=200)
    job_type: str = Field(default="epub_radar")  # epub_radar | topic_digest
    interval_minutes: int = Field(default=1440, ge=5, le=43200)


class IngestKnowledgeRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    content: str = ""
    filename: str = ""
    content_base64: str = ""
    scope: str = Field(default="user")  # user | team


class BotAskRequest(BaseModel):
    text: str = Field(..., min_length=1)
    user_id: str = "bot_user"
    conversation_id: str | None = None
    top_k: int = Field(default=6, ge=1, le=15)
    live_backfill: bool = True


class ArticleListResponse(BaseModel):
    total: int
    items: list[PubMedArticle]


class BookmarkRequest(BaseModel):
    pmid: str
    note: str = ""
    tags: list[str] = Field(default_factory=list)


class EnrichedBookmark(BaseModel):
    bookmark: BookmarkRecord
    article: PubMedArticle | None = None


class ExportRisRequest(BaseModel):
    pmids: list[str] = Field(default_factory=list)


class EpubSyncRequest(BaseModel):
    topic: str = ""
    retmax: int = Field(default=20, ge=5, le=100)


def _extract_bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return None


def create_app() -> FastAPI:
    service = create_retrieval_service()
    workspace_db_path = service.settings.sqlite_path.with_name("medcore_workspace.db")
    workspace = WorkspaceStore(workspace_db_path)
    knowledge = LocalKnowledgeStore(workspace_db_path)
    qa_agent = LiteratureQAAgent(retrieval=service, workspace=workspace, knowledge=knowledge)
    mcp_bridge = build_default_mcp_bridge()
    scheduler = JobScheduler(workspace=workspace, retrieval=service)
    bot_adapter = BotChannelAdapter(harness=qa_agent.harness)
    mcp_server = MedCoreMCPServer(retrieval=service, plugins=qa_agent.plugins, knowledge=knowledge)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await mcp_bridge.sync_into_registry(qa_agent.plugins)
        scheduler.start()
        try:
            yield
        finally:
            await scheduler.stop()

    application = FastAPI(
        title="MedCore Clinical Workbench API",
        version=__version__,
        description="Multi-user ToC clinical evidence retrieval, memory-aware QA agent, and Epub monitoring API.",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:3001",
            "http://127.0.0.1:3001",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.state.retrieval = service
    application.state.workspace = workspace
    application.state.qa_agent = qa_agent
    application.state.harness = qa_agent.harness
    application.state.plugins = qa_agent.plugins
    application.state.skills = qa_agent.skills
    application.state.mcp_bridge = mcp_bridge
    application.state.scheduler = scheduler
    application.state.knowledge = knowledge
    application.state.bot_adapter = bot_adapter
    application.state.mcp_server = mcp_server

    def get_optional_user(authorization: str | None = Header(default=None)) -> UserRecord | None:
        token = _extract_bearer(authorization)
        return workspace.get_user_by_token(token) if token else None

    def require_user(user: UserRecord | None = Depends(get_optional_user)) -> UserRecord:
        if user is None:
            raise HTTPException(status_code=401, detail="请先登录账号")
        return user

    def require_admin(user: UserRecord = Depends(require_user)) -> UserRecord:
        if user.role != "admin":
            raise HTTPException(status_code=403, detail="需要管理员权限")
        return user

    # =========================================================================
    # Health
    # =========================================================================

    @application.get("/health")
    async def health(user: UserRecord | None = Depends(get_optional_user)) -> dict[str, object]:
        uid = user.id if user else "guest"
        _, epub_total = service.store.list_articles(source="epub_ahead", limit=1, offset=0)
        _, guideline_total = service.store.list_articles(evidence_level="guideline", limit=1, offset=0)
        return {
            "status": "ok",
            "version": __version__,
            "storage_backend": service.settings.storage_backend,
            "corpus_size": service.store.count_articles(),
            "guideline_count": guideline_total,
            "epub_count": epub_total,
            "bookmark_count": len(workspace.list_bookmarks(user_id=uid)),
            "memory_count": len(workspace.list_memories(user_id=uid)),
            "llm_planner_enabled": service.settings.has_llm,
            "vector_enabled": service.settings.has_embedding,
            "rerank_enabled": service.settings.has_rerank,
            "plugin_count": len(qa_agent.plugins.list_plugins()),
            "skill_count": len(qa_agent.skills.list_skills()),
        }

    # =========================================================================
    # Auth & User Management (ToC)
    # =========================================================================

    @application.post("/v1/auth/register", response_model=AuthResponse)
    async def register(req: RegisterRequest) -> AuthResponse:
        try:
            user, token = workspace.register_user(
                email=req.email,
                password=req.password,
                display_name=req.display_name,
                specialty=req.specialty,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return AuthResponse(token=token, user=user)

    @application.post("/v1/auth/login", response_model=AuthResponse)
    async def login(req: LoginRequest) -> AuthResponse:
        try:
            res = workspace.authenticate_user(email=req.email, password=req.password)
        except ValueError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if res is None:
            raise HTTPException(status_code=401, detail="邮箱或密码错误")
        user, token = res
        return AuthResponse(token=token, user=user)

    @application.post("/v1/auth/logout")
    async def logout(authorization: str | None = Header(default=None)) -> dict[str, bool]:
        token = _extract_bearer(authorization)
        revoked = workspace.revoke_session(token) if token else False
        return {"revoked": revoked}

    @application.get("/v1/auth/me", response_model=UserRecord)
    async def get_me(user: UserRecord = Depends(require_user)) -> UserRecord:
        return user

    @application.patch("/v1/auth/me", response_model=UserRecord)
    async def update_me(
        req: UpdateProfileRequest,
        user: UserRecord = Depends(require_user),
    ) -> UserRecord:
        updated = workspace.update_user_profile(
            user_id=user.id,
            display_name=req.display_name,
            specialty=req.specialty,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="用户不存在")
        return updated

    @application.get("/v1/admin/users", response_model=list[UserAdminSummary])
    async def admin_list_users(_admin: UserRecord = Depends(require_admin)) -> list[UserAdminSummary]:
        return workspace.list_users_admin()

    @application.patch("/v1/admin/users/{target_user_id}", response_model=UserRecord)
    async def admin_toggle_user(
        target_user_id: str,
        req: AdminToggleUserRequest,
        admin: UserRecord = Depends(require_admin),
    ) -> UserRecord:
        if target_user_id == admin.id and not req.is_active:
            raise HTTPException(status_code=400, detail="不能禁用当前管理员账号")
        updated = workspace.set_user_active(target_user_id, req.is_active)
        if updated is None:
            raise HTTPException(status_code=404, detail="用户不存在")
        return updated

    # =========================================================================
    # Per-User Long-Term Memory
    # =========================================================================

    @application.get("/v1/memories", response_model=list[MemoryRecord])
    async def list_memories(user: UserRecord = Depends(require_user)) -> list[MemoryRecord]:
        return workspace.list_memories(user_id=user.id)

    @application.post("/v1/memories", response_model=MemoryRecord)
    async def create_memory(
        req: CreateMemoryRequest,
        user: UserRecord = Depends(require_user),
    ) -> MemoryRecord:
        return workspace.add_memory(
            user_id=user.id,
            content=req.content,
            category=req.category,
            source="explicit",
        )

    @application.delete("/v1/memories/{memory_id}")
    async def delete_memory(
        memory_id: str,
        user: UserRecord = Depends(require_user),
    ) -> dict[str, bool]:
        deleted = workspace.delete_memory(user_id=user.id, memory_id=memory_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="记忆条目不存在")
        return {"deleted": True}

    # =========================================================================
    # Retrieval & Ingestion
    # =========================================================================

    @application.post("/v1/pubmed/ingest", response_model=IngestResponse)
    async def ingest_pubmed(req: IngestRequest) -> IngestResponse:
        articles = await service.ingest_by_query(
            term=req.term,
            retmax=req.retmax,
            mindate=req.mindate,
            maxdate=req.maxdate,
        )
        return IngestResponse(
            ingested_count=len(articles),
            corpus_size=service.store.count_articles(),
            pmids=[a.pmid for a in articles],
        )

    @application.post("/v1/pubmed/search", response_model=SearchResponse)
    async def search_pubmed(req: SearchRequest) -> SearchResponse:
        return await service.search(
            query=req.query,
            top_k=req.top_k,
            filters=req.filters,
            live_backfill=req.live_backfill,
            backfill_limit=req.backfill_limit,
        )

    @application.post("/v1/pubmed/verify-citations", response_model=CitationCheckResult)
    async def verify_citations(req: VerifyCitationsRequest) -> CitationCheckResult:
        return service.verify_citations(
            answer_text=req.answer_text,
            allowed_pmids=req.allowed_pmids,
        )

    # =========================================================================
    # Agent Harness: Plugins & Clinical Skills Management
    # =========================================================================

    @application.get("/v1/plugins", response_model=list[PluginInfo])
    async def list_plugins() -> list[PluginInfo]:
        return qa_agent.plugins.list_plugins()

    @application.patch("/v1/plugins/{plugin_id}", response_model=PluginInfo)
    async def toggle_plugin(plugin_id: str, req: ToggleEnabledRequest) -> PluginInfo:
        updated = qa_agent.plugins.set_plugin_enabled(plugin_id, req.enabled)
        if updated is None:
            raise HTTPException(status_code=404, detail="插件不存在")
        return updated

    @application.get("/v1/skills")
    async def list_skills() -> list[dict[str, object]]:
        return [s.to_public_dict() for s in qa_agent.skills.list_skills()]

    @application.patch("/v1/skills/{skill_id}")
    async def toggle_skill(skill_id: str, req: ToggleEnabledRequest) -> dict[str, object]:
        updated = qa_agent.skills.set_skill_enabled(skill_id, req.enabled)
        if updated is None:
            raise HTTPException(status_code=404, detail="Skill 不存在")
        return updated.to_public_dict()

    @application.post("/v1/skills/reload")
    async def reload_skills() -> list[dict[str, object]]:
        return [s.to_public_dict() for s in qa_agent.skills.reload()]

    @application.get("/v1/mcp/servers", response_model=list[MCPServerConfig])
    async def list_mcp_servers() -> list[MCPServerConfig]:
        return mcp_bridge.list_servers()

    @application.post("/v1/mcp/reload", response_model=list[MCPServerConfig])
    async def reload_mcp_servers() -> list[MCPServerConfig]:
        mcp_bridge.load_configs()
        return await mcp_bridge.sync_into_registry(qa_agent.plugins)

    # =========================================================================
    # Scheduled & Async Automation Jobs (Phase 2)
    # =========================================================================

    @application.get("/v1/jobs", response_model=list[ScheduledJobRecord])
    async def list_jobs(
        user: UserRecord | None = Depends(get_optional_user),
    ) -> list[ScheduledJobRecord]:
        uid = user.id if user else "guest"
        return workspace.list_jobs(user_id=uid)

    @application.post("/v1/jobs", response_model=ScheduledJobRecord)
    async def create_job(
        req: CreateJobRequest,
        user: UserRecord | None = Depends(get_optional_user),
    ) -> ScheduledJobRecord:
        uid = user.id if user else "guest"
        job_type = req.job_type if req.job_type in ("epub_radar", "topic_digest") else "epub_radar"
        return workspace.create_job(
            user_id=uid,
            name=req.name,
            topic=req.topic,
            job_type=job_type,
            interval_minutes=req.interval_minutes,
        )

    @application.patch("/v1/jobs/{job_id}", response_model=ScheduledJobRecord)
    async def toggle_job(
        job_id: str,
        req: ToggleEnabledRequest,
        user: UserRecord | None = Depends(get_optional_user),
    ) -> ScheduledJobRecord:
        uid = user.id if user else "guest"
        updated = workspace.set_job_enabled(job_id=job_id, user_id=uid, enabled=req.enabled)
        if updated is None:
            raise HTTPException(status_code=404, detail="定时任务不存在")
        return updated

    @application.delete("/v1/jobs/{job_id}")
    async def delete_job(
        job_id: str,
        user: UserRecord | None = Depends(get_optional_user),
    ) -> dict[str, bool]:
        uid = user.id if user else "guest"
        deleted = workspace.delete_job(job_id=job_id, user_id=uid)
        if not deleted:
            raise HTTPException(status_code=404, detail="定时任务不存在")
        return {"deleted": True}

    @application.post("/v1/jobs/{job_id}/run", response_model=JobRunRecord)
    async def run_job_now(
        job_id: str,
        user: UserRecord | None = Depends(get_optional_user),
    ) -> JobRunRecord:
        uid = user.id if user else "guest"
        run = await scheduler.run_job_now(job_id=job_id, user_id=uid)
        if run is None:
            raise HTTPException(status_code=404, detail="定时任务不存在")
        return run

    @application.get("/v1/jobs/{job_id}/runs", response_model=list[JobRunRecord])
    async def list_job_runs(
        job_id: str,
        user: UserRecord | None = Depends(get_optional_user),
    ) -> list[JobRunRecord]:
        uid = user.id if user else "guest"
        return workspace.list_job_runs(job_id=job_id, user_id=uid)

    # =========================================================================
    # Phase 3: Private & Department Guideline Chunk RAG Knowledge Base
    # =========================================================================

    @application.get("/v1/knowledge/docs", response_model=list[KnowledgeDocRecord])
    async def list_knowledge_docs(
        user: UserRecord | None = Depends(get_optional_user),
    ) -> list[KnowledgeDocRecord]:
        uid = user.id if user else "guest"
        return knowledge.list_documents(user_id=uid)

    @application.post("/v1/knowledge/docs", response_model=KnowledgeDocRecord)
    async def ingest_knowledge_doc(
        req: IngestKnowledgeRequest,
        user: UserRecord | None = Depends(get_optional_user),
    ) -> KnowledgeDocRecord:
        uid = user.id if user else "guest"
        text = req.content.strip()
        source_type = "markdown"
        if req.content_base64:
            try:
                raw_bytes = base64.b64decode(req.content_base64)
                text, source_type = extract_text_from_upload(req.filename or "upload.txt", raw_bytes)
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"文件解析失败：{exc}") from exc
        if not text:
            raise HTTPException(status_code=400, detail="请提供指南正文或上传文档文件")
        try:
            return knowledge.ingest_document(
                title=req.title,
                content=text,
                user_id=uid,
                scope=req.scope,
                filename=req.filename,
                source_type=source_type,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.delete("/v1/knowledge/docs/{doc_id}")
    async def delete_knowledge_doc(
        doc_id: str,
        user: UserRecord | None = Depends(get_optional_user),
    ) -> dict[str, bool]:
        uid = user.id if user else "guest"
        deleted = knowledge.delete_document(doc_id=doc_id, user_id=uid)
        if not deleted:
            raise HTTPException(status_code=404, detail="知识库文档不存在")
        return {"deleted": True}

    @application.get("/v1/knowledge/search", response_model=list[KnowledgeChunkHit])
    async def search_knowledge_chunks(
        q: str = Query(..., min_length=1),
        top_k: int = Query(default=4, ge=1, le=20),
        user: UserRecord | None = Depends(get_optional_user),
    ) -> list[KnowledgeChunkHit]:
        uid = user.id if user else "guest"
        return knowledge.search_chunks(query=q, user_id=uid, top_k=top_k)

    # =========================================================================
    # Phase 3: Grok-Bot Channel Adapters (Generic / Feishu / Telegram) & MCP Server
    # =========================================================================

    @application.post("/v1/channels/bot/ask", response_model=BotResponse)
    async def bot_ask(
        req: BotAskRequest,
        user: UserRecord | None = Depends(get_optional_user),
    ) -> BotResponse:
        uid = user.id if user else req.user_id
        return await bot_adapter.handle_message(
            text=req.text,
            user_id=uid,
            conversation_id=req.conversation_id,
            top_k=req.top_k,
            live_backfill=req.live_backfill,
        )

    @application.post("/v1/channels/feishu/webhook")
    async def feishu_webhook(payload: dict[str, Any]) -> dict[str, Any]:
        # Standard Feishu / Lark URL verification handshake
        if payload.get("type") == "url_verification" or "challenge" in payload:
            return {"challenge": payload.get("challenge", "")}
        event = payload.get("event") or {}
        message = event.get("message") or {}
        raw_content = message.get("content") or ""
        text = ""
        if isinstance(raw_content, str) and raw_content.startswith("{"):
            try:
                text = str(json.loads(raw_content).get("text") or "")
            except ValueError:
                text = raw_content
        else:
            text = str(raw_content or payload.get("text") or "")
        if not text.strip():
            return {"ok": True, "ignored": True}
        sender_id = str((event.get("sender") or {}).get("sender_id", {}).get("open_id") or "feishu_user")
        bot_res = await bot_adapter.handle_message(text=text, user_id=f"feishu:{sender_id}")
        return {"ok": True, "reply_markdown": bot_res.card_markdown, "conversation_id": bot_res.conversation_id}

    @application.post("/v1/channels/telegram/webhook")
    async def telegram_webhook(payload: dict[str, Any]) -> dict[str, Any]:
        msg = payload.get("message") or payload.get("edited_message") or {}
        text = str(msg.get("text") or "").strip()
        if not text:
            return {"ok": True, "ignored": True}
        chat_id = str((msg.get("chat") or {}).get("id") or "tg_user")
        bot_res = await bot_adapter.handle_message(text=text, user_id=f"tg:{chat_id}")
        return {
            "ok": True,
            "method": "sendMessage",
            "chat_id": chat_id,
            "text": bot_res.card_markdown[:4000],
            "parse_mode": "Markdown",
        }

    @application.post("/mcp")
    async def medcore_mcp_endpoint(payload: dict[str, Any]) -> dict[str, Any]:
        return await mcp_server.handle_jsonrpc(payload)

    # =========================================================================
    # Multi-Turn, Memory-Aware SSE Clinical QA & User-Isolated Conversations
    # =========================================================================

    @application.post("/v1/chat/stream")
    async def chat_stream(
        req: ChatStreamRequest,
        user: UserRecord | None = Depends(get_optional_user),
    ) -> StreamingResponse:
        uid = user.id if user else "guest"
        return StreamingResponse(
            qa_agent.stream_answer(
                query=req.query,
                user_id=uid,
                conversation_id=req.conversation_id,
                top_k=req.top_k,
                filters=req.filters,
                live_backfill=req.live_backfill,
                enabled_plugins=req.enabled_plugins,
                enabled_skills=req.enabled_skills,
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @application.get("/v1/conversations", response_model=list[ConversationSummary])
    async def list_conversations(
        limit: int = Query(default=50, ge=1, le=200),
        user: UserRecord | None = Depends(get_optional_user),
    ) -> list[ConversationSummary]:
        uid = user.id if user else "guest"
        return workspace.list_conversations(user_id=uid, limit=limit)

    @application.get("/v1/conversations/{conversation_id}", response_model=ConversationDetail)
    async def get_conversation(
        conversation_id: str,
        user: UserRecord | None = Depends(get_optional_user),
    ) -> ConversationDetail:
        uid = user.id if user else "guest"
        detail = workspace.get_conversation(conversation_id, user_id=uid)
        if detail is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return detail

    @application.delete("/v1/conversations/{conversation_id}")
    async def delete_conversation(
        conversation_id: str,
        user: UserRecord | None = Depends(get_optional_user),
    ) -> dict[str, bool]:
        uid = user.id if user else "guest"
        deleted = workspace.delete_conversation(conversation_id, user_id=uid)
        if not deleted:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return {"deleted": True}

    @application.get("/v1/conversations/{conversation_id}/export/markdown", response_class=PlainTextResponse)
    async def export_conversation_markdown(
        conversation_id: str,
        token: str | None = Query(default=None),
        user: UserRecord | None = Depends(get_optional_user),
    ) -> PlainTextResponse:
        resolved_user = user or (workspace.get_user_by_token(token) if token else None)
        uid = resolved_user.id if resolved_user else "guest"
        detail = workspace.get_conversation(conversation_id, user_id=uid)
        if detail is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        md = conversation_to_markdown(detail)
        return PlainTextResponse(
            content=md,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="medcore-{conversation_id}.md"'},
        )

    # =========================================================================
    # Library & Epub Ahead of Print
    # =========================================================================

    @application.get("/v1/articles", response_model=ArticleListResponse)
    async def list_articles(
        source: str | None = Query(default=None),
        evidence_level: str | None = Query(default=None),
        year_gte: int | None = Query(default=None),
        humans_only: bool = Query(default=True),
        q: str | None = Query(default=None),
        limit: int = Query(default=24, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ) -> ArticleListResponse:
        items, total = service.store.list_articles(
            source=source,
            evidence_level=evidence_level,
            year_gte=year_gte,
            humans_only=humans_only,
            keyword=q,
            limit=limit,
            offset=offset,
        )
        return ArticleListResponse(total=total, items=items)

    @application.get("/v1/articles/{pmid}", response_model=PubMedArticle)
    async def get_article(pmid: str) -> PubMedArticle:
        found = service.store.get_by_pmids([pmid])
        if not found:
            raise HTTPException(status_code=404, detail="Article not found")
        return found[0]

    @application.post("/v1/epub/sync", response_model=IngestResponse)
    async def sync_epub(req: EpubSyncRequest) -> IngestResponse:
        term = TOP_EPUB_JOURNALS_QUERY
        if req.topic.strip():
            term = f"({TOP_EPUB_JOURNALS_QUERY}) AND ({req.topic.strip()})"
        articles = await service.ingest_by_query(term=term, retmax=req.retmax)
        return IngestResponse(
            ingested_count=len(articles),
            corpus_size=service.store.count_articles(),
            pmids=[a.pmid for a in articles],
        )

    # =========================================================================
    # Per-User Bookmarks & RIS Export
    # =========================================================================

    @application.get("/v1/bookmarks", response_model=list[EnrichedBookmark])
    async def list_bookmarks(
        user: UserRecord | None = Depends(get_optional_user),
    ) -> list[EnrichedBookmark]:
        uid = user.id if user else "guest"
        bookmarks = workspace.list_bookmarks(user_id=uid)
        pmids = [b.pmid for b in bookmarks]
        articles_map = {a.pmid: a for a in service.store.get_by_pmids(pmids)}
        return [EnrichedBookmark(bookmark=b, article=articles_map.get(b.pmid)) for b in bookmarks]

    @application.post("/v1/bookmarks", response_model=BookmarkRecord)
    async def save_bookmark(
        req: BookmarkRequest,
        user: UserRecord | None = Depends(get_optional_user),
    ) -> BookmarkRecord:
        uid = user.id if user else "guest"
        return workspace.save_bookmark(pmid=req.pmid, user_id=uid, note=req.note, tags=req.tags)

    @application.delete("/v1/bookmarks/{pmid}")
    async def remove_bookmark(
        pmid: str,
        user: UserRecord | None = Depends(get_optional_user),
    ) -> dict[str, bool]:
        uid = user.id if user else "guest"
        removed = workspace.remove_bookmark(pmid=pmid, user_id=uid)
        return {"removed": removed}

    @application.post("/v1/export/ris", response_class=PlainTextResponse)
    async def export_ris(
        req: ExportRisRequest,
        user: UserRecord | None = Depends(get_optional_user),
    ) -> PlainTextResponse:
        uid = user.id if user else "guest"
        pmids = req.pmids or [b.pmid for b in workspace.list_bookmarks(user_id=uid)]
        articles = service.store.get_by_pmids(pmids)
        ris_text = articles_to_ris(articles)
        return PlainTextResponse(
            content=ris_text,
            media_type="application/x-research-info-systems; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="medcore-citations.ris"'},
        )

    # =========================================================================
    # Multi-Source Public Data (Europe PMC, OpenAlex, ClinicalTrials, medRxiv)
    # & Yila-Style Verified Medical Citation Generator
    # =========================================================================

    multi_ingestor = MultiSourceIngestor(retrieval=service)
    application.state.multi_ingestor = multi_ingestor

    @application.get("/v1/sources/status")
    async def sources_status() -> dict[str, Any]:
        counts: dict[str, int] = {}
        for src in ("pubmed", "epub_ahead", "europepmc", "openalex", "clinicaltrials", "medrxiv"):
            _, cnt = service.store.list_articles(source=src, humans_only=False, limit=1, offset=0)
            counts[src] = cnt
        return {
            "total": service.store.count_articles(),
            "supported_sources": list(SUPPORTED_SOURCES),
            "counts": counts,
        }

    @application.post("/v1/sources/ingest")
    async def ingest_multi_source(req: MultiSourceIngestRequest) -> dict[str, Any]:
        return await multi_ingestor.ingest(
            query=req.query,
            sources=req.sources,
            per_source_limit=req.per_source_limit,
        )

    @application.get("/v1/articles/{pmid}/fulltext")
    async def get_article_fulltext(pmid: str) -> dict[str, Any]:
        found = service.store.get_by_pmids([pmid])
        if not found:
            raise HTTPException(status_code=404, detail="Article not found")
        art = found[0]
        pmcid = art.pmcid
        if not pmcid:
            # Try resolving PMCID via Europe PMC on the fly
            try:
                epmc_hits = await multi_ingestor.europepmc.search(query=f"EXT_ID:{pmid}", page_size=1)
                if epmc_hits and epmc_hits[0].pmcid:
                    pmcid = epmc_hits[0].pmcid
                    art.pmcid = pmcid
                    service.store.upsert_articles([art])
            except Exception:
                pmcid = None
        if not pmcid:
            return {
                "pmid": pmid,
                "pmcid": None,
                "has_fulltext": False,
                "sections": [],
                "message": "该文献暂未收录于开放获取全文库 (PMC/Europe PMC)，当前展示结构化摘要。",
            }
        try:
            sections = await multi_ingestor.europepmc.fetch_fulltext_sections(pmcid)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"拉取 Europe PMC 全文失败: {exc}") from exc
        return {
            "pmid": pmid,
            "pmcid": pmcid,
            "has_fulltext": len(sections) > 0,
            "sections": sections,
        }

    @application.post("/v1/citations/format")
    async def format_citations(req: CitationFormatRequest) -> dict[str, Any]:
        style = req.style.strip().lower()
        if style not in CITATION_STYLES:
            raise HTTPException(
                status_code=400,
                detail=f"不支持的引文格式 '{req.style}'，支持：{', '.join(CITATION_STYLES)}",
            )

        articles: list[PubMedArticle] = []
        clean_ids = [i.strip() for i in req.identifiers if i.strip()]

        if clean_ids:
            # 1. Resolve from local DB first
            local_found = service.store.get_by_pmids(clean_ids)
            found_map = {a.pmid: a for a in local_found}
            missing_pmids = [i for i in clean_ids if i not in found_map and i.isdigit()]
            missing_dois = [i for i in clean_ids if i not in found_map and "/" in i]

            # 2. Fetch missing numeric PMIDs live from PubMed
            if missing_pmids:
                try:
                    fetched = await service.pubmed_client.efetch(missing_pmids)
                    if fetched:
                        await service.ingest_articles(fetched)
                        for a in fetched:
                            found_map[a.pmid] = a
                except Exception:
                    pass

            # 3. Fetch missing DOIs live from Europe PMC
            for doi in missing_dois[:10]:
                try:
                    epmc = await multi_ingestor.europepmc.search(query=f'DOI:"{doi}"', page_size=1)
                    if epmc:
                        await service.ingest_articles(epmc)
                        found_map[doi] = epmc[0]
                except Exception:
                    pass

            for ident in clean_ids:
                if ident in found_map:
                    articles.append(found_map[ident])
        elif req.query.strip():
            res = await service.search(query=req.query.strip(), top_k=req.limit, live_backfill=True)
            articles = [h.article for h in res.hits]

        formatted = format_bibliography(articles, style=style)
        combined_text = "\n\n".join(item["formatted"] for item in formatted)
        return {
            "style": style,
            "supported_styles": list(CITATION_STYLES),
            "count": len(formatted),
            "items": formatted,
            "combined_text": combined_text,
        }

    # =========================================================================
    # Clinical Biostatistics Lab & Word (.docx) / PowerPoint (.pptx) Exports
    # =========================================================================

    @application.get("/v1/biostats/sample")
    async def get_biostats_sample() -> dict[str, str]:
        return {
            "name": "ICU 脓毒症休克早期去甲肾上腺素队列示例 (n=24)",
            "group_col": "group",
            "csv_text": SAMPLE_SEPSIS_CSV.strip(),
        }

    @application.post("/v1/biostats/analyze")
    async def run_biostats_analysis(req: BiostatsAnalyzeRequest) -> dict[str, Any]:
        try:
            return analyze_clinical_csv(csv_text=req.csv_text, group_col=req.group_col)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.get("/v1/conversations/{conversation_id}/export/docx")
    async def export_conversation_docx(
        conversation_id: str,
        style: str = Query(default="vancouver"),
        token: str | None = Query(default=None),
        user: UserRecord | None = Depends(get_optional_user),
    ) -> Response:
        resolved_user = user or (workspace.get_user_by_token(token) if token else None)
        uid = resolved_user.id if resolved_user else "guest"
        detail = workspace.get_conversation(conversation_id, user_id=uid)
        if detail is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        payload = export_conversation_to_docx(detail, citation_style=style)
        return Response(
            content=payload,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="medcore-{conversation_id}.docx"'},
        )

    @application.get("/v1/conversations/{conversation_id}/export/pptx")
    async def export_conversation_pptx(
        conversation_id: str,
        style: str = Query(default="vancouver"),
        token: str | None = Query(default=None),
        user: UserRecord | None = Depends(get_optional_user),
    ) -> Response:
        resolved_user = user or (workspace.get_user_by_token(token) if token else None)
        uid = resolved_user.id if resolved_user else "guest"
        detail = workspace.get_conversation(conversation_id, user_id=uid)
        if detail is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        payload = export_conversation_to_pptx(detail, citation_style=style)
        return Response(
            content=payload,
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            headers={"Content-Disposition": f'attachment; filename="medcore-{conversation_id}.pptx"'},
        )

    return application


app = create_app()
