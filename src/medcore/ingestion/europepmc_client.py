from __future__ import annotations

import xml.etree.ElementTree as ET

import httpx

from medcore.ingestion.pubmed_client import (
    classify_evidence_level,
    classify_journal_tier,
    detect_animal_only,
)
from medcore.schemas.pubmed import PubMedArticle

EUROPEPMC_SEARCH_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
EUROPEPMC_FULLTEXT_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"


class EuropePMCClient:
    """Async client for Europe PMC (PubMed + Open Access full text + citation counts)."""

    def __init__(self, timeout: float = 25.0) -> None:
        self._timeout = timeout

    async def search(self, query: str, page_size: int = 20) -> list[PubMedArticle]:
        params = {
            "query": query,
            "resultType": "core",
            "format": "json",
            "pageSize": str(min(page_size, 100)),
            "sort": "CITED desc",
        }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(EUROPEPMC_SEARCH_URL, params=params)
            resp.raise_for_status()
            payload = resp.json()

        results: list[PubMedArticle] = []
        for item in payload.get("resultList", {}).get("result", []):
            pmid = str(item.get("pmid") or "").strip()
            pmcid = str(item.get("pmcid") or "").strip() or None
            doi = str(item.get("doi") or "").strip() or None
            record_id = pmid or pmcid or str(item.get("id") or "").strip()
            if not record_id:
                continue

            title = str(item.get("title") or "").strip()
            if not title:
                continue

            abstract = str(item.get("abstractText") or "").strip()
            journal = str(item.get("journalInfo", {}).get("journal", {}).get("title") or item.get("journalTitle") or "").strip()
            journal_iso = str(item.get("journalInfo", {}).get("journal", {}).get("isoabbreviation") or "").strip()
            pub_year_raw = item.get("pubYear")
            pub_year = int(pub_year_raw) if pub_year_raw and str(pub_year_raw).isdigit() else None

            authors: list[str] = []
            for au in item.get("authorList", {}).get("author", []):
                full_name = au.get("fullName") or au.get("collectiveName")
                if full_name:
                    authors.append(str(full_name))

            pub_types = [
                str(pt)
                for pt in item.get("pubTypeList", {}).get("pubType", [])
                if pt
            ]
            mesh_terms = [
                str(m.get("descriptorName"))
                for m in item.get("meshHeadingList", {}).get("meshHeading", [])
                if m.get("descriptorName")
            ]

            raw_url = (
                f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
                if pmid
                else f"https://europepmc.org/article/MED/{record_id}"
            )
            results.append(
                PubMedArticle(
                    pmid=record_id,
                    pmcid=pmcid,
                    doi=doi,
                    title=title,
                    abstract=abstract,
                    journal=journal,
                    journal_iso=journal_iso or journal,
                    pub_year=pub_year,
                    pub_date=str(item.get("firstPublicationDate") or pub_year or ""),
                    authors=authors,
                    pub_types=pub_types,
                    mesh_terms=mesh_terms,
                    evidence_level=classify_evidence_level(pub_types, title),
                    journal_tier=classify_journal_tier(journal, journal_iso),
                    is_retracted=any("retract" in pt.lower() for pt in pub_types),
                    is_animal_only=detect_animal_only(mesh_terms, title, journal, journal_iso),
                    citation_count=int(item.get("citedByCount") or 0),
                    source="europepmc",
                    raw_url=raw_url,
                )
            )
        return results

    async def fetch_fulltext_sections(self, pmcid: str) -> list[dict[str, str]]:
        """Fetch Open Access full-text sections from Europe PMC XML when PMCID is available."""
        clean_id = pmcid.strip().upper()
        if not clean_id.startswith("PMC"):
            clean_id = f"PMC{clean_id}"
        url = EUROPEPMC_FULLTEXT_URL.format(pmcid=clean_id)
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            root = ET.fromstring(resp.text)

        sections: list[dict[str, str]] = []
        for sec in root.findall(".//body//sec"):
            sec_title = "".join(sec.find("title").itertext()).strip() if sec.find("title") is not None else "Section"
            paragraphs = [
                " ".join("".join(p.itertext()).split())
                for p in sec.findall("p")
                if "".join(p.itertext()).strip()
            ]
            if paragraphs:
                sections.append({"heading": sec_title, "text": "\n\n".join(paragraphs)})
        return sections[:20]
