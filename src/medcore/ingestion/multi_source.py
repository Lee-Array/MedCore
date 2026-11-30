from __future__ import annotations

import asyncio
from typing import Any

from medcore.ingestion.clinicaltrials_client import ClinicalTrialsClient
from medcore.ingestion.europepmc_client import EuropePMCClient
from medcore.ingestion.openalex_client import OpenAlexClient
from medcore.ingestion.preprints_client import MedRxivClient
from medcore.retrieval.service import RetrievalService
from medcore.schemas.pubmed import PubMedArticle

SUPPORTED_SOURCES = ("pubmed", "europepmc", "openalex", "clinicaltrials", "medrxiv")


class MultiSourceIngestor:
    """
    Parallel biomedical multi-source ingestor across all major public academic APIs:
      - PubMed (NCBI E-utilities)
      - Europe PMC (OA full-text + citation counts)
      - OpenAlex (250M+ open scholarly graph)
      - ClinicalTrials.gov API v2 (global clinical trials)
      - medRxiv (recent clinical preprints)
    """

    def __init__(self, retrieval: RetrievalService) -> None:
        self._retrieval = retrieval
        self.europepmc = EuropePMCClient()
        self.openalex = OpenAlexClient(mailto=retrieval.settings.ncbi_email)
        self.clinicaltrials = ClinicalTrialsClient()
        self.medrxiv = MedRxivClient()

    async def ingest(
        self,
        query: str,
        sources: list[str] | None = None,
        per_source_limit: int = 15,
    ) -> dict[str, Any]:
        selected = [s for s in (sources or list(SUPPORTED_SOURCES)) if s in SUPPORTED_SOURCES]
        if not selected:
            selected = ["pubmed", "europepmc", "openalex"]

        async def _fetch_one(src: str) -> tuple[str, list[PubMedArticle], str | None]:
            try:
                if src == "pubmed":
                    arts = await self._retrieval.pubmed_client.search_and_fetch(
                        term=query,
                        retmax=per_source_limit,
                    )
                elif src == "europepmc":
                    arts = await self.europepmc.search(query=query, page_size=per_source_limit)
                elif src == "openalex":
                    arts = await self.openalex.search(query=query, per_page=per_source_limit)
                elif src == "clinicaltrials":
                    arts = await self.clinicaltrials.search(query=query, page_size=per_source_limit)
                elif src == "medrxiv":
                    arts = await self.medrxiv.search_recent(query=query, days=21, limit=per_source_limit)
                else:
                    arts = []
                return src, arts, None
            except Exception as exc:
                return src, [], f"{type(exc).__name__}: {exc}".strip(": ")

        gathered = await asyncio.gather(*(_fetch_one(s) for s in selected))

        # Deduplicate across sources (prefer richer PubMed/Europe PMC record when PMID/DOI matches)
        by_key: dict[str, PubMedArticle] = {}
        per_source_counts: dict[str, int] = {}
        errors: dict[str, str] = {}

        for src, arts, err in gathered:
            per_source_counts[src] = len(arts)
            if err:
                errors[src] = err
            for art in arts:
                dedup_key = art.pmid or (art.doi or art.title.lower())
                if dedup_key not in by_key:
                    by_key[dedup_key] = art
                else:
                    # Merge citation_count & pmcid if newly fetched source has them
                    existing = by_key[dedup_key]
                    if art.citation_count > existing.citation_count:
                        existing.citation_count = art.citation_count
                    if art.pmcid and not existing.pmcid:
                        existing.pmcid = art.pmcid

        deduped = list(by_key.values())
        ingested = await self._retrieval.ingest_articles(deduped)

        return {
            "query": query,
            "sources_requested": selected,
            "per_source_fetched": per_source_counts,
            "deduped_ingested": ingested,
            "corpus_size": self._retrieval.store.count_articles(),
            "errors": errors,
        }
