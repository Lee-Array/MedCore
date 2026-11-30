from __future__ import annotations

from collections.abc import AsyncIterator

from medcore.core.stream_protocol import format_sse
from medcore.db.workspace_store import WorkspaceStore
from medcore.harness.builtin_plugins import build_default_registry, build_default_skill_loader
from medcore.harness.registry import PluginRegistry, SkillLoader
from medcore.harness.runtime import MedCoreHarness
from medcore.harness.types import RunRequest
from medcore.knowledge.store import LocalKnowledgeStore
from medcore.retrieval.service import RetrievalService
from medcore.schemas.pubmed import SearchFilters


class LiteratureQAAgent:
    """
    Web-SSE facade over MedCoreHarness.
    Preserves full backward compatibility with the original LiteratureQAAgent API
    while delegating execution to the modular Agent Harness, PluginRegistry, and SkillLoader.
    """

    def __init__(
        self,
        retrieval: RetrievalService,
        workspace: WorkspaceStore,
        plugins: PluginRegistry | None = None,
        skills: SkillLoader | None = None,
        knowledge: LocalKnowledgeStore | None = None,
    ) -> None:
        self._retrieval = retrieval
        self._workspace = workspace
        self.plugins = plugins or build_default_registry()
        self.skills = skills or build_default_skill_loader()
        self.knowledge = knowledge
        self.harness = MedCoreHarness(
            retrieval=retrieval,
            workspace=workspace,
            plugins=self.plugins,
            skills=self.skills,
            knowledge=self.knowledge,
        )

    async def stream_answer(
        self,
        query: str,
        user_id: str = "guest",
        conversation_id: str | None = None,
        top_k: int = 8,
        filters: SearchFilters | None = None,
        live_backfill: bool = True,
        enabled_plugins: list[str] | None = None,
        enabled_skills: list[str] | None = None,
    ) -> AsyncIterator[str]:
        req = RunRequest(
            query=query,
            user_id=user_id,
            conversation_id=conversation_id,
            channel="web",
            top_k=top_k,
            filters=filters,
            live_backfill=live_backfill,
            enabled_plugins=enabled_plugins,
            enabled_skills=enabled_skills,
        )
        async for ev in self.harness.run(req):
            yield format_sse(ev.event, ev.data)
