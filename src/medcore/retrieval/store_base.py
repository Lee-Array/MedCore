from __future__ import annotations

from abc import ABC, abstractmethod

from medcore.schemas.pubmed import PubMedArticle, SearchFilters


class PubMedStore(ABC):
    """Storage-agnostic contract so MedCore can switch between SQLite, PostgreSQL, or ES/Qdrant cleanly."""

    @abstractmethod
    def upsert_articles(
        self,
        articles: list[PubMedArticle],
        embeddings: list[list[float]] | None = None,
    ) -> int:
        """Insert or update normalized PubMed articles and optional embeddings."""

    @abstractmethod
    def search_bm25(
        self,
        terms: list[str],
        filters: SearchFilters,
        limit: int = 60,
    ) -> list[tuple[PubMedArticle, float]]:
        """Keyword / BM25 lexical recall returning (article, score) ordered best-first."""

    @abstractmethod
    def search_vector(
        self,
        query_vector: list[float],
        filters: SearchFilters,
        limit: int = 60,
    ) -> list[tuple[PubMedArticle, float]]:
        """Dense vector cosine recall returning (article, similarity) ordered best-first."""

    @abstractmethod
    def get_by_pmids(self, pmids: list[str]) -> list[PubMedArticle]:
        """Fetch exact articles by PMID list."""

    @abstractmethod
    def list_articles(
        self,
        *,
        source: str | None = None,
        evidence_level: str | None = None,
        year_gte: int | None = None,
        humans_only: bool = True,
        keyword: str | None = None,
        limit: int = 30,
        offset: int = 0,
    ) -> tuple[list[PubMedArticle], int]:
        """Browse and filter local articles with total count."""

    @abstractmethod
    def count_articles(self) -> int:
        """Return total number of stored articles."""
