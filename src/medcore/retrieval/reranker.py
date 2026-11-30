from __future__ import annotations

import datetime as dt

from medcore.retrieval.embeddings import CrossEncoderRerankProvider
from medcore.schemas.pubmed import (
    EvidenceLevel,
    JournalTier,
    PubMedArticle,
    RetrievedHit,
    ScoreBreakdown,
)

# Evidence-Based Medicine (EBM) hierarchy multipliers
EVIDENCE_MULTIPLIERS: dict[EvidenceLevel, float] = {
    EvidenceLevel.GUIDELINE: 1.45,
    EvidenceLevel.META_ANALYSIS: 1.32,
    EvidenceLevel.RCT: 1.25,
    EvidenceLevel.OBSERVATIONAL: 1.05,
    EvidenceLevel.REVIEW: 1.00,
    EvidenceLevel.OTHER: 0.95,
    EvidenceLevel.CASE_REPORT: 0.72,
}

JOURNAL_MULTIPLIERS: dict[JournalTier, float] = {
    JournalTier.TOP_GENERAL: 1.22,
    JournalTier.TOP_SPECIALTY: 1.12,
    JournalTier.STANDARD: 1.00,
}


def compute_recency_multiplier(pub_year: int | None, current_year: int | None = None) -> float:
    """Smooth recency boost rewarding recent clinical evidence without erasing landmark trials."""
    if not pub_year:
        return 0.92
    now_year = current_year or dt.date.today().year
    age = max(0, now_year - pub_year)
    if age <= 2:
        return 1.18
    if age <= 5:
        return 1.10
    if age <= 10:
        return 1.00
    if age <= 15:
        return 0.92
    return 0.85


class EvidenceReranker:
    """Stages 3 & 4: RRF Fusion -> Cross-Encoder Rerank -> EBM Evidence/Recency/Journal Boosting."""

    def __init__(
        self,
        cross_encoder: CrossEncoderRerankProvider | None = None,
        rrf_k: int = 60,
    ) -> None:
        self._cross_encoder = cross_encoder
        self._rrf_k = rrf_k

    async def fuse_and_rank(
        self,
        query: str,
        bm25_hits: list[tuple[PubMedArticle, float]],
        vector_hits: list[tuple[PubMedArticle, float]],
        top_k: int = 10,
        rerank_pool_size: int = 30,
    ) -> list[RetrievedHit]:
        # 1. RRF Fusion across BM25 and Dense Vector recall
        articles_by_pmid: dict[str, PubMedArticle] = {}
        bm25_ranks: dict[str, int] = {}
        vector_ranks: dict[str, int] = {}
        rrf_scores: dict[str, float] = {}

        for rank, (art, _score) in enumerate(bm25_hits, start=1):
            articles_by_pmid[art.pmid] = art
            bm25_ranks[art.pmid] = rank
            rrf_scores[art.pmid] = rrf_scores.get(art.pmid, 0.0) + 1.0 / (self._rrf_k + rank)

        for rank, (art, _score) in enumerate(vector_hits, start=1):
            articles_by_pmid[art.pmid] = art
            vector_ranks[art.pmid] = rank
            rrf_scores[art.pmid] = rrf_scores.get(art.pmid, 0.0) + 1.0 / (self._rrf_k + rank)

        if not articles_by_pmid:
            return []

        # Take top RRF candidates into Cross-Encoder Rerank pool
        sorted_pmids = sorted(rrf_scores.keys(), key=lambda p: rrf_scores[p], reverse=True)
        pool_pmids = sorted_pmids[:rerank_pool_size]
        pool_articles = [articles_by_pmid[p] for p in pool_pmids]

        # 2. Optional Cross-Encoder Reranking
        rerank_scores: list[float] | None = None
        if self._cross_encoder and self._cross_encoder.enabled:
            docs = [a.embedding_text()[:2500] for a in pool_articles]
            try:
                rerank_scores = await self._cross_encoder.rerank(query=query, documents=docs)
            except Exception:
                rerank_scores = None

        # Normalize RRF scores to [0, 1] when cross-encoder is unavailable
        max_rrf = max((rrf_scores[p] for p in pool_pmids), default=1.0) or 1.0

        scored_hits: list[RetrievedHit] = []
        for idx, art in enumerate(pool_articles):
            rrf_val = rrf_scores[art.pmid]
            ce_val = rerank_scores[idx] if rerank_scores is not None else None
            base_relevance = ce_val if ce_val is not None else (rrf_val / max_rrf)

            ev_mult = EVIDENCE_MULTIPLIERS.get(art.evidence_level, 1.0)
            rec_mult = compute_recency_multiplier(art.pub_year)
            jour_mult = JOURNAL_MULTIPLIERS.get(art.journal_tier, 1.0)
            final_score = base_relevance * ev_mult * rec_mult * jour_mult

            scored_hits.append(
                RetrievedHit(
                    citation_id=0,  # Assigned after final sort
                    article=art,
                    score=ScoreBreakdown(
                        bm25_rank=bm25_ranks.get(art.pmid),
                        vector_rank=vector_ranks.get(art.pmid),
                        rrf_score=round(rrf_val, 6),
                        rerank_score=round(ce_val, 6) if ce_val is not None else None,
                        evidence_multiplier=ev_mult,
                        recency_multiplier=rec_mult,
                        journal_multiplier=jour_mult,
                        final_score=round(final_score, 6),
                    ),
                )
            )

        scored_hits.sort(key=lambda h: h.score.final_score, reverse=True)
        final_hits = scored_hits[:top_k]
        for idx, hit in enumerate(final_hits, start=1):
            hit.citation_id = idx
        return final_hits
