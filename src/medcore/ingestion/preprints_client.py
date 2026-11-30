from __future__ import annotations

import datetime as dt

import httpx

from medcore.ingestion.pubmed_client import detect_animal_only
from medcore.schemas.pubmed import EvidenceLevel, JournalTier, PubMedArticle

MEDRXIV_API_BASE = "https://api.biorxiv.org/details/medrxiv"


class MedRxivClient:
    """Async client for medRxiv medical preprints (narrow recent window + local keyword match)."""

    def __init__(self, timeout: float = 25.0) -> None:
        self._timeout = timeout

    async def search_recent(
        self,
        query: str,
        days: int = 21,
        limit: int = 15,
    ) -> list[PubMedArticle]:
        end_date = dt.date.today()
        start_date = end_date - dt.timedelta(days=min(days, 30))
        url = f"{MEDRXIV_API_BASE}/{start_date.isoformat()}/{end_date.isoformat()}/0/json"

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            payload = resp.json()

        terms = [t.lower() for t in query.split() if len(t) >= 2]
        results: list[PubMedArticle] = []
        for item in payload.get("collection", []):
            title = str(item.get("title") or "").strip()
            abstract = str(item.get("abstract") or "").strip()
            category = str(item.get("category") or "").strip()
            haystack = f"{title} {abstract} {category}".lower()

            if terms and not any(t in haystack for t in terms):
                continue

            doi = str(item.get("doi") or "").strip()
            if not doi or not title:
                continue
            record_id = f"MEDRXIV-{doi.split('/')[-1]}"
            pub_date = str(item.get("date") or "")
            pub_year = int(pub_date[:4]) if len(pub_date) >= 4 and pub_date[:4].isdigit() else None
            authors = [a.strip() for a in str(item.get("authors") or "").split(";") if a.strip()]

            results.append(
                PubMedArticle(
                    pmid=record_id,
                    doi=doi,
                    title=title,
                    abstract=abstract,
                    journal=f"medRxiv ({category})" if category else "medRxiv",
                    journal_iso="medRxiv",
                    pub_year=pub_year,
                    pub_date=pub_date or None,
                    authors=authors,
                    pub_types=["Preprint"],
                    mesh_terms=[category] if category else [],
                    evidence_level=EvidenceLevel.OTHER,
                    journal_tier=JournalTier.STANDARD,
                    is_retracted=False,
                    is_animal_only=detect_animal_only([], title, "medRxiv", "medRxiv"),
                    source="medrxiv",
                    raw_url=f"https://www.medrxiv.org/content/{doi}",
                )
            )
            if len(results) >= limit:
                break
        return results
