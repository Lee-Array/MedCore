from __future__ import annotations

import asyncio
import time
import xml.etree.ElementTree as ET
from typing import Iterable

import httpx

from medcore.config import Settings
from medcore.schemas.pubmed import EvidenceLevel, JournalTier, PubMedArticle

EUTILS_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"

TOP_GENERAL_JOURNALS = {
    "n engl j med",
    "the new england journal of medicine",
    "new england journal of medicine",
    "lancet",
    "the lancet",
    "jama",
    "bmj",
    "ann intern med",
    "annals of internal medicine",
}

TOP_SPECIALTY_JOURNALS = {
    "nat med",
    "nature medicine",
    "nature",
    "science",
    "cell",
    "circulation",
    "eur heart j",
    "european heart journal",
    "j am coll cardiol",
    "intensive care med",
    "intensive care medicine",
    "crit care med",
    "critical care medicine",
    "crit care",
    "am j respir crit care med",
    "lancet respir med",
    "lancet oncol",
    "lancet neurol",
    "lancet infect dis",
    "j clin oncol",
    "ann emerg med",
    "chest",
    "j trauma acute care surg",
    "resuscitation",
    "gastroenterology",
    "hepatology",
    "diabetes care",
}


def classify_evidence_level(pub_types: Iterable[str], title: str = "") -> EvidenceLevel:
    """Map PubMed PublicationType list + title hints to EBM hierarchy."""
    lowered = {pt.strip().lower() for pt in pub_types if pt}
    title_l = title.lower()

    if lowered & {"practice guideline", "guideline", "consensus development conference"} or (
        "guideline" in title_l or "consensus" in title_l
    ):
        return EvidenceLevel.GUIDELINE

    if lowered & {"meta-analysis", "systematic review", "network meta-analysis"} or (
        "meta-analysis" in title_l or "systematic review" in title_l
    ):
        return EvidenceLevel.META_ANALYSIS

    if lowered & {
        "randomized controlled trial",
        "clinical trial, phase iii",
        "clinical trial, phase iv",
        "pragmatic clinical trial",
        "equivalence trial",
    } or "randomized" in title_l:
        return EvidenceLevel.RCT

    if lowered & {
        "observational study",
        "cohort studies",
        "multicenter study",
        "comparative study",
        "clinical trial",
        "clinical trial, phase ii",
    }:
        return EvidenceLevel.OBSERVATIONAL

    if "review" in lowered:
        return EvidenceLevel.REVIEW

    if "case reports" in lowered or "case report" in title_l:
        return EvidenceLevel.CASE_REPORT

    return EvidenceLevel.OTHER


def classify_journal_tier(journal: str, journal_iso: str = "") -> JournalTier:
    """Classify journal authority tier for clinical ranking boost."""
    candidates = [c.strip().lower() for c in (journal, journal_iso) if c and c.strip()]
    if set(candidates) & TOP_GENERAL_JOURNALS:
        return JournalTier.TOP_GENERAL
    if set(candidates) & TOP_SPECIALTY_JOURNALS:
        return JournalTier.TOP_SPECIALTY

    # Recognize major high-impact clinical sibling journals (Lancet *, JAMA *, Nature *, BMJ *)
    high_impact_prefixes = (
        "lancet ",
        "the lancet ",
        "jama ",
        "nat ",
        "nature ",
        "bmj ",
    )
    for name in candidates:
        if name.startswith(high_impact_prefixes):
            return JournalTier.TOP_SPECIALTY

    return JournalTier.STANDARD


ANIMAL_TITLE_KEYWORDS = {
    "dogs",
    "dog",
    "canine",
    "mice",
    "mouse",
    "murine",
    "rats",
    "rat",
    "rodent",
    "rodents",
    "porcine",
    "swine",
    "pig",
    "pigs",
    "piglets",
    "rabbit",
    "rabbits",
    "sheep",
    "ovine",
    "feline",
    "cats",
    "equine",
    "horses",
    "bovine",
    "monkey",
    "monkeys",
    "macaque",
    "zebrafish",
}


def detect_animal_only(
    mesh_terms: Iterable[str],
    title: str = "",
    journal: str = "",
    journal_iso: str = "",
) -> bool:
    """Detect preclinical animal or veterinary studies so clinician searches exclude them by default."""
    mesh_lower = {m.strip().lower() for m in mesh_terms if m}
    has_humans = "humans" in mesh_lower
    has_animals = "animals" in mesh_lower

    if has_animals and not has_humans:
        return True

    # Veterinary journals
    journal_blob = f"{journal} {journal_iso}".lower()
    if any(tok in journal_blob for tok in ("veterinary", " vet ", "j am vet", "vet med", "vet surg", "vet anaesth")):
        return True

    # Title-level animal model detection (for brand-new articles without MeSH indexing yet)
    if not has_humans:
        import re

        title_words = set(re.findall(r"[a-z]+", title.lower()))
        if title_words & ANIMAL_TITLE_KEYWORDS:
            return True

    return False


def _extract_text(elem: ET.Element | None) -> str:
    if elem is None:
        return ""
    import re

    raw = "".join(elem.itertext()).strip()
    return re.sub(r"</?(?:p|i|b|u|em|strong|sup|sub|br)\s*/?>", "", raw, flags=re.IGNORECASE).strip()


def _parse_year(medline: ET.Element) -> tuple[int | None, str | None]:
    pub_date_el = medline.find(".//Journal/JournalIssue/PubDate")
    if pub_date_el is None:
        return None, None
    year_text = _extract_text(pub_date_el.find("Year"))
    month_text = _extract_text(pub_date_el.find("Month"))
    day_text = _extract_text(pub_date_el.find("Day"))
    medline_date = _extract_text(pub_date_el.find("MedlineDate"))

    if not year_text and medline_date:
        digits = "".join(ch for ch in medline_date[:4] if ch.isdigit())
        if len(digits) == 4:
            year_text = digits

    pub_year = int(year_text) if year_text.isdigit() else None
    parts = [p for p in (year_text, month_text, day_text) if p]
    pub_date = "-".join(parts) if parts else (medline_date or None)
    return pub_year, pub_date


def parse_pubmed_xml(xml_text: str) -> list[PubMedArticle]:
    """Parse NCBI efetch XML payload into strongly-typed PubMedArticle objects."""
    root = ET.fromstring(xml_text)
    articles: list[PubMedArticle] = []

    for article_node in root.findall(".//PubmedArticle"):
        medline = article_node.find("MedlineCitation")
        if medline is None:
            continue

        pmid = _extract_text(medline.find("PMID"))
        if not pmid:
            continue

        art_el = medline.find("Article")
        if art_el is None:
            continue

        title = _extract_text(art_el.find("ArticleTitle"))

        # Structured or unstructured abstract
        abstract_parts: list[str] = []
        for ab_el in art_el.findall(".//Abstract/AbstractText"):
            text = _extract_text(ab_el)
            if not text:
                continue
            label = ab_el.attrib.get("Label")
            abstract_parts.append(f"{label}: {text}" if label else text)
        abstract = "\n".join(abstract_parts)

        journal = _extract_text(art_el.find(".//Journal/Title"))
        journal_iso = _extract_text(art_el.find(".//Journal/ISOAbbreviation"))
        pub_year, pub_date = _parse_year(medline)

        # Authors
        authors: list[str] = []
        for author_el in art_el.findall(".//AuthorList/Author"):
            last = _extract_text(author_el.find("LastName"))
            initials = _extract_text(author_el.find("Initials"))
            collective = _extract_text(author_el.find("CollectiveName"))
            if last:
                authors.append(f"{last} {initials}".strip())
            elif collective:
                authors.append(collective)

        # DOI
        doi: str | None = None
        for id_el in article_node.findall(".//PubmedData/ArticleIdList/ArticleId"):
            if id_el.attrib.get("IdType") == "doi":
                doi = _extract_text(id_el) or None
                break

        # Publication types
        pub_types = [
            _extract_text(pt)
            for pt in art_el.findall(".//PublicationTypeList/PublicationType")
            if _extract_text(pt)
        ]

        # MeSH terms
        mesh_terms = [
            _extract_text(desc)
            for desc in medline.findall(".//MeshHeadingList/MeshHeading/DescriptorName")
            if _extract_text(desc)
        ]

        # Author keywords
        keywords = [
            _extract_text(kw)
            for kw in medline.findall(".//KeywordList/Keyword")
            if _extract_text(kw)
        ]

        language = _extract_text(art_el.find("Language")) or "eng"

        # Retraction detection (CRITICAL for clinical safety)
        lowered_types = {pt.lower() for pt in pub_types}
        has_retraction_ref = any(
            cc.attrib.get("RefType") in {"RetractionIn", "RetractionOf"}
            for cc in medline.findall(".//CommentsCorrectionsList/CommentsCorrections")
        )
        is_retracted = bool(
            lowered_types & {"retracted publication", "retraction of publication"}
            or has_retraction_ref
        )

        # Detect Epub ahead of print status
        pub_status = _extract_text(article_node.find(".//PubmedData/PublicationStatus")).lower()
        source = "epub_ahead" if pub_status == "aheadofprint" else "pubmed"

        articles.append(
            PubMedArticle(
                pmid=pmid,
                doi=doi,
                title=title,
                abstract=abstract,
                journal=journal,
                journal_iso=journal_iso,
                pub_year=pub_year,
                pub_date=pub_date,
                authors=authors,
                pub_types=pub_types,
                mesh_terms=mesh_terms,
                keywords=keywords,
                language=language,
                evidence_level=classify_evidence_level(pub_types, title),
                journal_tier=classify_journal_tier(journal, journal_iso),
                is_retracted=is_retracted,
                is_animal_only=detect_animal_only(mesh_terms, title, journal, journal_iso),
                source=source,
                raw_url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
            )
        )

    return articles


class PubMedClient:
    """Async NCBI E-utilities client with built-in rate limiting."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        # NCBI allows 3 req/s without key, 10 req/s with API key
        self._min_interval = 0.12 if settings.ncbi_api_key else 0.36
        self._last_request_ts = 0.0
        self._lock = asyncio.Lock()

    def _base_params(self) -> dict[str, str]:
        params = {
            "tool": self._settings.ncbi_tool,
            "email": self._settings.ncbi_email,
        }
        if self._settings.ncbi_api_key:
            params["api_key"] = self._settings.ncbi_api_key
        return params

    async def _throttle(self) -> None:
        async with self._lock:
            now = time.monotonic()
            wait = self._min_interval - (now - self._last_request_ts)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_request_ts = time.monotonic()

    async def esearch(
        self,
        term: str,
        retmax: int = 50,
        sort: str = "relevance",
        mindate: str | None = None,
        maxdate: str | None = None,
    ) -> list[str]:
        """Search PubMed and return matching PMIDs."""
        params = {
            **self._base_params(),
            "db": "pubmed",
            "term": term,
            "retmode": "json",
            "retmax": str(retmax),
            "sort": sort,
        }
        if mindate:
            params["mindate"] = mindate
            params["datetype"] = "pdat"
        if maxdate:
            params["maxdate"] = maxdate
            params["datetype"] = "pdat"

        await self._throttle()
        async with httpx.AsyncClient(timeout=self._settings.ncbi_timeout_seconds) as client:
            resp = await client.get(f"{EUTILS_BASE}/esearch.fcgi", params=params)
            resp.raise_for_status()
            payload = resp.json()
            return list(payload.get("esearchresult", {}).get("idlist", []))

    async def efetch(self, pmids: list[str], batch_size: int = 100) -> list[PubMedArticle]:
        """Fetch full article metadata & abstracts in batches."""
        if not pmids:
            return []

        results: list[PubMedArticle] = []
        async with httpx.AsyncClient(timeout=self._settings.ncbi_timeout_seconds) as client:
            for start in range(0, len(pmids), batch_size):
                batch = pmids[start : start + batch_size]
                params = {
                    **self._base_params(),
                    "db": "pubmed",
                    "id": ",".join(batch),
                    "retmode": "xml",
                }
                await self._throttle()
                resp = await client.get(f"{EUTILS_BASE}/efetch.fcgi", params=params)
                resp.raise_for_status()
                results.extend(parse_pubmed_xml(resp.text))
        return results

    async def search_and_fetch(
        self,
        term: str,
        retmax: int = 50,
        sort: str = "relevance",
        mindate: str | None = None,
        maxdate: str | None = None,
    ) -> list[PubMedArticle]:
        """Convenience helper: esearch followed by efetch."""
        pmids = await self.esearch(
            term=term,
            retmax=retmax,
            sort=sort,
            mindate=mindate,
            maxdate=maxdate,
        )
        return await self.efetch(pmids)
