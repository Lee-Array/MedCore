from __future__ import annotations

import httpx

from medcore.schemas.pubmed import EvidenceLevel, JournalTier, PubMedArticle

CLINICALTRIALS_API_V2 = "https://clinicaltrials.gov/api/v2/studies"


class ClinicalTrialsClient:
    """Async client for ClinicalTrials.gov REST API v2 (global clinical trials registry)."""

    def __init__(self, timeout: float = 25.0) -> None:
        self._timeout = timeout

    async def search(self, query: str, page_size: int = 15) -> list[PubMedArticle]:
        params = {
            "query.term": query,
            "pageSize": str(min(page_size, 50)),
            "format": "json",
        }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.get(CLINICALTRIALS_API_V2, params=params)
            resp.raise_for_status()
            payload = resp.json()

        results: list[PubMedArticle] = []
        for study in payload.get("studies", []):
            proto = study.get("protocolSection") or {}
            ident = proto.get("identificationModule") or {}
            status_mod = proto.get("statusModule") or {}
            desc_mod = proto.get("descriptionModule") or {}
            design_mod = proto.get("designModule") or {}
            cond_mod = proto.get("conditionsModule") or {}
            arms_mod = proto.get("armsInterventionsModule") or {}
            sponsor_mod = proto.get("sponsorCollaboratorsModule") or {}

            nct_id = str(ident.get("nctId") or "").strip()
            title = str(ident.get("officialTitle") or ident.get("briefTitle") or "").strip()
            if not nct_id or not title:
                continue

            overall_status = str(status_mod.get("overallStatus") or "")
            start_date = str((status_mod.get("startDateStruct") or {}).get("date") or "")
            pub_year = int(start_date[:4]) if len(start_date) >= 4 and start_date[:4].isdigit() else None

            phases = design_mod.get("phases") or []
            study_type = str(design_mod.get("studyType") or "")
            allocation = str((design_mod.get("designInfo") or {}).get("allocation") or "")

            conditions = [str(c) for c in (cond_mod.get("conditions") or [])]
            interventions = [
                str(iv.get("name"))
                for iv in (arms_mod.get("interventions") or [])
                if iv.get("name")
            ]
            lead_sponsor = str((sponsor_mod.get("leadSponsor") or {}).get("name") or "ClinicalTrials.gov")

            summary = str(desc_mod.get("briefSummary") or "").strip()
            abstract_parts = [
                f"STATUS: {overall_status} | PHASE: {', '.join(phases) or 'N/A'} | TYPE: {study_type}",
            ]
            if interventions:
                abstract_parts.append(f"INTERVENTIONS: {', '.join(interventions[:6])}")
            if summary:
                abstract_parts.append(f"SUMMARY: {summary}")

            is_rct = "RANDOMIZED" in allocation.upper() or "PHASE3" in "".join(phases).upper()
            evidence = EvidenceLevel.RCT if is_rct else EvidenceLevel.OBSERVATIONAL

            results.append(
                PubMedArticle(
                    pmid=nct_id,
                    title=f"[{nct_id}] {title}",
                    abstract="\n".join(abstract_parts),
                    journal=f"ClinicalTrials.gov ({lead_sponsor})",
                    journal_iso="ClinicalTrials.gov",
                    pub_year=pub_year,
                    pub_date=start_date or None,
                    authors=[lead_sponsor],
                    pub_types=[study_type, *phases] if study_type else list(phases),
                    mesh_terms=conditions,
                    keywords=interventions[:8],
                    evidence_level=evidence,
                    journal_tier=JournalTier.STANDARD,
                    is_retracted=False,
                    is_animal_only=False,
                    source="clinicaltrials",
                    raw_url=f"https://clinicaltrials.gov/study/{nct_id}",
                )
            )
        return results
