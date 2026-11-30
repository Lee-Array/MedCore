from __future__ import annotations

import httpx

from medcore.ingestion.pubmed_client import (
    classify_evidence_level,
    classify_journal_tier,
    detect_animal_only,
)
from medcore.schemas.pubmed import PubMedArticle

OPENALEX_WORKS_URL = "https://api.openalex.org/works"


def _reconstruct_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    """Reconstruct plain abstract text from OpenAlex inverted index representation."""
    if not inverted_index:
        return ""
    max_pos = 0
    for positions in inverted_index.values():
        for pos in positions:
            if pos > max_pos:
                max_pos = pos
    words = [""] * (max_pos + 1)
    for word, positions in inverted_index.items():
        for pos in positions:
            if 0 <= pos <= max_pos:
                words[pos] = word
    return " ".join(w for w in words if w).strip()


class OpenAlexClient:
    """Async client for OpenAlex (250M+ open scholarly works, citations, and journal metadata)."""

    def __init__(self, mailto: str = "research@example.com", timeout: float = 25.0) -> None:
        self._mailto = mailto
        self._timeout = timeout

    async def search(self, query: str, per_page: int = 20) -> list[PubMedArticle]:
        params = {
            "search": query,
            "per-page": str(min(per_page, 50)),
            "sort": "cited_by_count:desc",
            "mailto": self._mailto,
        }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(OPENALEX_WORKS_URL, params=params)
            resp.raise_for_status()
            payload = resp.json()

        results: list[PubMedArticle] = []
        for work in payload.get("results", []):
            title = str(work.get("display_name") or work.get("title") or "").strip()
            if not title:
                continue

            ids = work.get("ids") or {}
            pmid_url = str(ids.get("pmid") or "")
            pmid = pmid_url.rstrip("/").split("/")[-1] if "pubmed" in pmid_url else ""
            oa_short_id = str(work.get("id") or "").rstrip("/").split("/")[-1]
            record_id = pmid or f"OA-{oa_short_id}"
            if not record_id:
                continue

            doi_raw = str(work.get("doi") or "")
            doi = doi_raw.replace("https://doi.org/", "").strip() or None

            abstract = _reconstruct_abstract(work.get("abstract_inverted_index"))
            loc = work.get("primary_location") or {}
            source_obj = loc.get("source") or {}
            journal = str(source_obj.get("display_name") or "").strip()

            pub_year = work.get("publication_year")
            pub_date = str(work.get("publication_date") or pub_year or "")

            authors = [
                str(au.get("author", {}).get("display_name"))
                for au in work.get("authorships", [])
                if au.get("author", {}).get("display_name")
            ]

            mesh_terms = [
                str(m.get("descriptor_name"))
                for m in work.get("mesh", [])
                if m.get("descriptor_name")
            ]
            concepts = [
                str(c.get("display_name"))
                for c in work.get("concepts", [])[:6]
                if c.get("display_name")
            ]
            work_type = str(work.get("type") or "")
            pub_types = [work_type] if work_type else []

            raw_url = (
                f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
                if pmid
                else (doi_raw or str(work.get("id") or ""))
            )

            results.append(
                PubMedArticle(
                    pmid=record_id,
                    doi=doi,
                    title=title,
                    abstract=abstract,
                    journal=journal,
                    journal_iso=journal,
                    pub_year=int(pub_year) if pub_year else None,
                    pub_date=pub_date,
                    authors=authors,
                    pub_types=pub_types,
                    mesh_terms=mesh_terms,
                    keywords=concepts,
                    evidence_level=classify_evidence_level(pub_types, title),
                    journal_tier=classify_journal_tier(journal, journal),
                    is_retracted=bool(work.get("is_retracted", False)),
                    is_animal_only=detect_animal_only(mesh_terms, title, journal, journal),
                    citation_count=int(work.get("cited_by_count") or 0),
                    source="openalex",
                    raw_url=raw_url,
                )
            )
        return results
