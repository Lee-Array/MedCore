from __future__ import annotations

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from medcore import __version__
from medcore.agents.literature_qa import LiteratureQAAgent
from medcore.db.workspace_store import (
    BookmarkRecord,
    ConversationDetail,
    ConversationSummary,
    MemoryRecord,
    UserAdminSummary,
    UserRecord,
    WorkspaceStore,
)
from medcore.harness.types import PluginInfo
from medcore.retrieval.service import create_retrieval_service
from medcore.schemas.pubmed import (
    CitationCheckResult,
    PubMedArticle,
    SearchFilters,
    SearchResponse,
)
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
    application = FastAPI(
        title="MedCore Clinical Workbench API",
        version=__version__,
        description="Multi-user ToC clinical evidence retrieval, memory-aware QA agent, and Epub monitoring API.",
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

    service = create_retrieval_service()
    workspace_db_path = service.settings.sqlite_path.with_name("medcore_workspace.db")
    workspace = WorkspaceStore(workspace_db_path)
    qa_agent = LiteratureQAAgent(retrieval=service, workspace=workspace)

    application.state.retrieval = service
    application.state.workspace = workspace
    application.state.qa_agent = qa_agent
    application.state.harness = qa_agent.harness
    application.state.plugins = qa_agent.plugins
    application.state.skills = qa_agent.skills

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

    return application


app = create_app()
