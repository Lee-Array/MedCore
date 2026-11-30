from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class EvidenceLevel(StrEnum):
    """Evidence-Based Medicine (EBM) hierarchy for ranking & filtering."""

    GUIDELINE = "guideline"
    META_ANALYSIS = "meta_analysis"
    RCT = "rct"
    OBSERVATIONAL = "observational"
    REVIEW = "review"
    CASE_REPORT = "case_report"
    OTHER = "other"


class JournalTier(StrEnum):
    """Journal authority tier for clinical signal boosting."""

    TOP_GENERAL = "top_general"      # NEJM, Lancet, JAMA, BMJ, Ann Intern Med
    TOP_SPECIALTY = "top_specialty"  # Nature Med, Circulation, Intensive Care Med, etc.
    STANDARD = "standard"


class PubMedArticle(BaseModel):
    """Normalized biomedical article/trial record stored in MedCore."""

    pmid: str
    pmcid: str | None = None
    doi: str | None = None
    title: str
    abstract: str = ""
    journal: str = ""
    journal_iso: str = ""
    pub_year: int | None = None
    pub_date: str | None = None
    authors: list[str] = Field(default_factory=list)
    pub_types: list[str] = Field(default_factory=list)
    mesh_terms: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    language: str = "eng"
    evidence_level: EvidenceLevel = EvidenceLevel.OTHER
    journal_tier: JournalTier = JournalTier.STANDARD
    is_retracted: bool = False
    is_animal_only: bool = False
    citation_count: int = 0
    source: str = "pubmed"  # pubmed | epub_ahead | europepmc | openalex | clinicaltrials | medrxiv
    raw_url: str = ""

    def embedding_text(self) -> str:
        """Compact, information-dense text used for vector embedding."""
        parts = [f"Title: {self.title}"]
        if self.mesh_terms:
            parts.append(f"MeSH: {', '.join(self.mesh_terms[:12])}")
        if self.pub_types:
            parts.append(f"Type: {', '.join(self.pub_types[:5])}")
        if self.abstract:
            parts.append(f"Abstract: {self.abstract}")
        return "\n".join(parts)


class SearchFilters(BaseModel):
    """Hard metadata filters applied before/during retrieval."""

    year_gte: int | None = None
    year_lte: int | None = None
    evidence_levels: list[EvidenceLevel] = Field(default_factory=list)
    journals: list[str] = Field(default_factory=list)
    include_retracted: bool = False
    humans_only: bool = True


class SearchQueryPlan(BaseModel):
    """Stage 1 output: normalized medical query plan."""

    original_query: str
    english_query: str
    bm25_terms: list[str] = Field(default_factory=list)
    mesh_terms: list[str] = Field(default_factory=list)
    pubmed_boolean_query: str = ""
    pico: dict[str, str] = Field(default_factory=dict)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    planner_mode: str = "rule"  # rule | llm


class ScoreBreakdown(BaseModel):
    """Transparent scoring trace for debugging and clinician trust."""

    bm25_rank: int | None = None
    vector_rank: int | None = None
    rrf_score: float = 0.0
    rerank_score: float | None = None
    evidence_multiplier: float = 1.0
    recency_multiplier: float = 1.0
    journal_multiplier: float = 1.0
    final_score: float = 0.0


class RetrievedHit(BaseModel):
    """Single ranked PubMed hit returned to agents or UI."""

    citation_id: int
    article: PubMedArticle
    score: ScoreBreakdown


class SearchResponse(BaseModel):
    """Full response returned by RetrievalService."""

    plan: SearchQueryPlan
    total_candidates: int
    live_backfill_count: int = 0
    hits: list[RetrievedHit] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class CitationCheckResult(BaseModel):
    """Result of verifying LLM-cited PMIDs against retrieved context."""

    valid_pmids: list[str] = Field(default_factory=list)
    hallucinated_pmids: list[str] = Field(default_factory=list)
    is_clean: bool = True
