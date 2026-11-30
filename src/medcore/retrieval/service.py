from __future__ import annotations

import re

from medcore.config import Settings, get_settings
from medcore.ingestion.pubmed_client import PubMedClient
from medcore.retrieval.embeddings import CrossEncoderRerankProvider, EmbeddingProvider
from medcore.retrieval.postgres_store import PostgresPubMedStore
from medcore.retrieval.query_planner import MedicalQueryPlanner
from medcore.retrieval.reranker import EvidenceReranker
from medcore.retrieval.sqlite_store import SQLitePubMedStore
from medcore.retrieval.store_base import PubMedStore
from medcore.schemas.pubmed import (
    CitationCheckResult,
    PubMedArticle,
    SearchFilters,
    SearchResponse,
)


class RetrievalService:
    """High-precision 5-stage PubMed retrieval & citation verification service."""

    def __init__(
        self,
        settings: Settings,
        store: PubMedStore,
        pubmed_client: PubMedClient,
        planner: MedicalQueryPlanner,
        embedder: EmbeddingProvider,
        reranker: EvidenceReranker,
    ) -> None:
        self.settings = settings
        self.store = store
        self.pubmed_client = pubmed_client
        self.planner = planner
        self.embedder = embedder
        self.reranker = reranker

    async def ingest_by_query(
        self,
        term: str,
        retmax: int = 50,
        mindate: str | None = None,
        maxdate: str | None = None,
    ) -> list[PubMedArticle]:
        """Fetch live PubMed articles by query, optionally embed, and upsert into local store."""
        articles = await self.pubmed_client.search_and_fetch(
            term=term,
            retmax=retmax,
            mindate=mindate,
            maxdate=maxdate,
        )
        if not articles:
            return []

        embeddings: list[list[float]] | None = None
        if self.embedder.enabled:
            embeddings = await self.embedder.embed_texts([a.embedding_text() for a in articles])

        self.store.upsert_articles(articles, embeddings=embeddings)
        return articles

    async def ingest_articles(self, articles: list[PubMedArticle]) -> int:
        """Upsert pre-parsed PubMedArticle objects (useful for batch files, Epub monitors, or tests)."""
        if not articles:
            return 0
        embeddings: list[list[float]] | None = None
        if self.embedder.enabled:
            embeddings = await self.embedder.embed_texts([a.embedding_text() for a in articles])
        return self.store.upsert_articles(articles, embeddings=embeddings)

    async def search(
        self,
        query: str,
        top_k: int | None = None,
        filters: SearchFilters | None = None,
        live_backfill: bool = False,
        backfill_limit: int = 25,
    ) -> SearchResponse:
        """
        Execute the 5-stage medical retrieval pipeline:
        1. Medical Query Planning (CN->EN, MeSH, PICO, Hard Filters)
        2. Multi-Channel Hybrid Recall (BM25 + Dense Vector + optional Live PubMed Backfill)
        3. RRF Fusion + Cross-Encoder Rerank
        4. EBM Evidence / Recency / Journal Boosting
        5. Structured Citation Output
        """
        k = top_k or self.settings.default_top_k
        recall_k = max(self.settings.default_recall_k, k * 4)

        # Stage 1: Query understanding & hard filter extraction
        plan = await self.planner.plan(query=query, explicit_filters=filters)

        # Stage 2a: Local BM25 (tiered AND -> OR) + Vector recall
        bm25_hits = self.store.search_bm25(terms=plan.bm25_terms, filters=plan.filters, limit=recall_k)

        query_vec = await self.embedder.embed_query(plan.english_query) if self.embedder.enabled else None
        vector_hits = (
            self.store.search_vector(query_vector=query_vec, filters=plan.filters, limit=recall_k)
            if query_vec is not None
            else []
        )

        # Stage 2b: Optional Live PubMed Backfill when local corpus is sparse or caller requests fresh hits
        live_backfill_count = 0
        live_backfill_error: str | None = None
        if live_backfill and (len(bm25_hits) < k or not bm25_hits):
            live_term = plan.pubmed_boolean_query or plan.english_query
            mindate = f"{plan.filters.year_gte}/01/01" if plan.filters.year_gte else None
            maxdate = f"{plan.filters.year_lte}/12/31" if plan.filters.year_lte else None
            try:
                fetched = await self.ingest_by_query(
                    term=live_term,
                    retmax=backfill_limit,
                    mindate=mindate,
                    maxdate=maxdate,
                )
                live_backfill_count = len(fetched)
                if live_backfill_count > 0:
                    bm25_hits = self.store.search_bm25(terms=plan.bm25_terms, filters=plan.filters, limit=recall_k)
                    if query_vec is not None:
                        vector_hits = self.store.search_vector(
                            query_vector=query_vec,
                            filters=plan.filters,
                            limit=recall_k,
                        )
            except Exception as exc:
                # Never fail the clinician's query just because NCBI PubMed timed out or rate-limited
                live_backfill_error = f"{type(exc).__name__}: {exc}".strip(": ")

        # Stages 3 & 4: RRF + Cross-Encoder Rerank + EBM Boosting
        ranked_hits = await self.reranker.fuse_and_rank(
            query=plan.english_query,
            bm25_hits=bm25_hits,
            vector_hits=vector_hits,
            top_k=k,
        )

        unique_candidates = len({a.pmid for a, _ in bm25_hits} | {a.pmid for a, _ in vector_hits})

        return SearchResponse(
            plan=plan,
            total_candidates=unique_candidates,
            live_backfill_count=live_backfill_count,
            hits=ranked_hits,
            metadata={
                "storage_backend": self.settings.storage_backend,
                "corpus_size": self.store.count_articles(),
                "vector_enabled": self.embedder.enabled,
                "rerank_enabled": self.settings.has_rerank,
                "live_backfill_error": live_backfill_error,
            },
        )

    @staticmethod
    def verify_citations(answer_text: str, allowed_pmids: list[str]) -> CitationCheckResult:
        """Stage 5 guardrail: verify every PMID mentioned in an LLM answer exists in retrieved hits."""
        cited = sorted(set(re.findall(r"(?:PMID[:\s#]*)(\d{6,9})", answer_text, flags=re.IGNORECASE)))
        allowed_set = set(allowed_pmids)
        valid = [p for p in cited if p in allowed_set]
        hallucinated = [p for p in cited if p not in allowed_set]
        return CitationCheckResult(
            valid_pmids=valid,
            hallucinated_pmids=hallucinated,
            is_clean=len(hallucinated) == 0,
        )


def create_retrieval_service(settings: Settings | None = None) -> RetrievalService:
    """Factory wiring all pluggable MedCore retrieval components."""
    cfg = settings or get_settings()
    if cfg.storage_backend == "postgres":
        store: PubMedStore = PostgresPubMedStore(cfg.postgres_dsn)
    else:
        store = SQLitePubMedStore(cfg.sqlite_path)

    return RetrievalService(
        settings=cfg,
        store=store,
        pubmed_client=PubMedClient(cfg),
        planner=MedicalQueryPlanner(cfg),
        embedder=EmbeddingProvider(cfg),
        reranker=EvidenceReranker(CrossEncoderRerankProvider(cfg)),
    )
