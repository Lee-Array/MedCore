from __future__ import annotations

import datetime as dt
import json
import re

import httpx

from medcore.config import Settings
from medcore.schemas.pubmed import EvidenceLevel, SearchFilters, SearchQueryPlan

# Built-in high-frequency Chinese -> English clinical term & MeSH dictionary
# Serves as instant deterministic fallback when LLM is not configured.
CN_EN_MEDICAL_GLOSSARY: list[tuple[str, str, str]] = [
    ("脓毒症休克", "septic shock", "Shock, Septic"),
    ("感染性休克", "septic shock", "Shock, Septic"),
    ("脓毒症", "sepsis", "Sepsis"),
    ("败血症", "sepsis", "Sepsis"),
    ("急性呼吸窘迫综合征", "acute respiratory distress syndrome ARDS", "Respiratory Distress Syndrome"),
    ("创伤性休克", "traumatic hemorrhagic shock", "Shock, Hemorrhagic"),
    ("失血性休克", "hemorrhagic shock", "Shock, Hemorrhagic"),
    ("创伤", "trauma", "Wounds and Injuries"),
    ("颅脑损伤", "traumatic brain injury TBI", "Brain Injuries, Traumatic"),
    ("心脏骤停", "cardiac arrest", "Heart Arrest"),
    ("心肺复苏", "cardiopulmonary resuscitation CPR", "Cardiopulmonary Resuscitation"),
    ("心肌梗死", "myocardial infarction", "Myocardial Infarction"),
    ("心梗", "myocardial infarction", "Myocardial Infarction"),
    ("脑卒中", "stroke", "Stroke"),
    ("缺血性卒中", "ischemic stroke", "Ischemic Stroke"),
    ("肺栓塞", "pulmonary embolism", "Pulmonary Embolism"),
    ("急性肾损伤", "acute kidney injury AKI", "Acute Kidney Injury"),
    ("机械通气", "mechanical ventilation", "Respiration, Artificial"),
    ("去甲肾上腺素", "norepinephrine", "Norepinephrine"),
    ("血管加压素", "vasopressin", "Vasopressins"),
    ("氨甲环酸", "tranexamic acid", "Tranexamic Acid"),
    ("抗凝", "anticoagulation", "Anticoagulants"),
    ("溶栓", "thrombolysis", "Thrombolytic Therapy"),
    ("糖尿病", "diabetes mellitus", "Diabetes Mellitus"),
    ("高血压", "hypertension", "Hypertension"),
    ("心力衰竭", "heart failure", "Heart Failure"),
    ("心衰", "heart failure", "Heart Failure"),
    ("房颤", "atrial fibrillation", "Atrial Fibrillation"),
    ("肺炎", "pneumonia", "Pneumonia"),
    ("抗生素", "antibiotics antimicrobial", "Anti-Bacterial Agents"),
    ("糖皮质激素", "corticosteroids hydrocortisone", "Glucocorticoids"),
    ("液体复苏", "fluid resuscitation", "Fluid Therapy"),
    ("重症", "critical care ICU", "Critical Care"),
    ("急诊", "emergency medicine", "Emergency Medicine"),
]

EVIDENCE_HINTS: list[tuple[str, EvidenceLevel]] = [
    ("指南", EvidenceLevel.GUIDELINE),
    ("共识", EvidenceLevel.GUIDELINE),
    ("guideline", EvidenceLevel.GUIDELINE),
    ("consensus", EvidenceLevel.GUIDELINE),
    ("meta", EvidenceLevel.META_ANALYSIS),
    ("荟萃", EvidenceLevel.META_ANALYSIS),
    ("系统评价", EvidenceLevel.META_ANALYSIS),
    ("systematic review", EvidenceLevel.META_ANALYSIS),
    ("rct", EvidenceLevel.RCT),
    ("随机对照", EvidenceLevel.RCT),
    ("randomized", EvidenceLevel.RCT),
]

SYSTEM_PROMPT = """You are a senior clinical librarian and medical search strategist.
Convert the clinician's query (Chinese or English) into a precise structured JSON search plan for PubMed and a local medical evidence database.
Return ONLY valid JSON with these exact keys:
{
  "english_query": "concise English clinical search query",
  "bm25_terms": ["key", "exact", "terms", "or", "drug names"],
  "mesh_terms": ["Standard MeSH Term 1", "Standard MeSH Term 2"],
  "pubmed_boolean_query": "PubMed boolean query using [MeSH Terms] and [Title/Abstract]",
  "pico": {"P": "", "I": "", "C": "", "O": ""},
  "year_gte": null,
  "year_lte": null,
  "evidence_levels": []
}
Valid values for evidence_levels: guideline, meta_analysis, rct, observational, review, case_report.
Only set year_gte/year_lte/evidence_levels if the user explicitly asks for them (e.g., '近3年', '2022年后', '最新RCT', '指南')."""


class MedicalQueryPlanner:
    """Stage 1: Convert clinician natural language into structured medical query plan."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def plan(
        self,
        query: str,
        explicit_filters: SearchFilters | None = None,
    ) -> SearchQueryPlan:
        if self._settings.has_llm:
            try:
                plan = await self._plan_with_llm(query)
            except Exception:
                plan = self._plan_with_rules(query)
        else:
            plan = self._plan_with_rules(query)

        # Merge caller's explicit filters (explicit filters always take precedence)
        if explicit_filters:
            if explicit_filters.year_gte is not None:
                plan.filters.year_gte = explicit_filters.year_gte
            if explicit_filters.year_lte is not None:
                plan.filters.year_lte = explicit_filters.year_lte
            if explicit_filters.evidence_levels:
                plan.filters.evidence_levels = explicit_filters.evidence_levels
            if explicit_filters.journals:
                plan.filters.journals = explicit_filters.journals
            plan.filters.include_retracted = explicit_filters.include_retracted
            plan.filters.humans_only = explicit_filters.humans_only

        return plan

    async def _plan_with_llm(self, query: str) -> SearchQueryPlan:
        base_url = self._settings.llm_base_url.rstrip("/")
        url = f"{base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._settings.llm_model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": query},
            ],
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            data = json.loads(content)

        ev_levels: list[EvidenceLevel] = []
        for raw_ev in data.get("evidence_levels") or []:
            try:
                ev_levels.append(EvidenceLevel(raw_ev))
            except ValueError:
                continue

        english_query = (data.get("english_query") or query).strip()
        bm25_terms = [t.strip() for t in (data.get("bm25_terms") or []) if t.strip()]
        mesh_terms = [m.strip() for m in (data.get("mesh_terms") or []) if m.strip()]
        boolean_q = (data.get("pubmed_boolean_query") or english_query).strip()

        return SearchQueryPlan(
            original_query=query,
            english_query=english_query,
            bm25_terms=bm25_terms or self._tokenize_english(english_query),
            mesh_terms=mesh_terms,
            pubmed_boolean_query=boolean_q,
            pico={k: str(v) for k, v in (data.get("pico") or {}).items() if v},
            filters=SearchFilters(
                year_gte=data.get("year_gte"),
                year_lte=data.get("year_lte"),
                evidence_levels=ev_levels,
            ),
            planner_mode="llm",
        )

    def _plan_with_rules(self, query: str) -> SearchQueryPlan:
        """Deterministic medical query normalization when no LLM key is configured."""
        now_year = dt.date.today().year
        lowered = query.lower()

        matched_en: list[str] = []
        matched_mesh: list[str] = []
        remaining = query

        for cn, en, mesh in CN_EN_MEDICAL_GLOSSARY:
            if cn in remaining:
                matched_en.append(en)
                if mesh not in matched_mesh:
                    matched_mesh.append(mesh)
                remaining = remaining.replace(cn, " ")

        # Keep any ASCII/English clinical terms, acronyms, drug names, PMIDs
        ascii_tokens = re.findall(r"[A-Za-z][A-Za-z0-9\-/]{1,}", remaining)
        # Filter out pure evidence words from content query
        stop_words = {"rct", "meta", "guideline", "consensus", "review", "latest", "recent"}
        content_ascii = [t for t in ascii_tokens if t.lower() not in stop_words]

        all_en_parts = matched_en + content_ascii
        deduped_words: list[str] = []
        seen_w: set[str] = set()
        for part in all_en_parts:
            for w in part.split():
                wl = w.lower()
                if wl not in seen_w:
                    seen_w.add(wl)
                    deduped_words.append(w)
        english_query = " ".join(deduped_words).strip() or query.strip()

        # Extract temporal hints: "2022年后", "2023年以后", "since 2021", "近3年"
        year_gte: int | None = None
        m_year = re.search(r"(20\d{2})\s*(?:年以?后|年以来|年至今|\+|after|since)", lowered)
        if m_year:
            year_gte = int(m_year.group(1))
        else:
            m_since = re.search(r"(?:since|after|from)\s+(20\d{2})", lowered)
            if m_since:
                year_gte = int(m_since.group(1))
            else:
                m_recent = re.search(r"近\s*(\d+)\s*年", lowered)
                if m_recent:
                    year_gte = now_year - int(m_recent.group(1))

        # Extract evidence-level hints
        ev_levels: list[EvidenceLevel] = []
        for kw, level in EVIDENCE_HINTS:
            if kw in lowered and level not in ev_levels:
                ev_levels.append(level)

        bm25_terms = self._tokenize_english(english_query)
        pubmed_boolean = self._build_pubmed_boolean(matched_mesh, bm25_terms, ev_levels)

        return SearchQueryPlan(
            original_query=query,
            english_query=english_query,
            bm25_terms=bm25_terms,
            mesh_terms=matched_mesh,
            pubmed_boolean_query=pubmed_boolean,
            filters=SearchFilters(
                year_gte=year_gte,
                evidence_levels=ev_levels,
            ),
            planner_mode="rule",
        )

    @staticmethod
    def _tokenize_english(text: str) -> list[str]:
        tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]{1,}", text)
        seen: set[str] = set()
        out: list[str] = []
        for tok in tokens:
            low = tok.lower()
            if low not in seen and low not in {"and", "or", "the", "for", "with", "of", "in", "to"}:
                seen.add(low)
                out.append(tok)
        return out

    @staticmethod
    def _build_pubmed_boolean(
        mesh_terms: list[str],
        terms: list[str],
        ev_levels: list[EvidenceLevel],
    ) -> str:
        clauses: list[str] = []
        if mesh_terms:
            mesh_clause = " OR ".join(f'"{m}"[MeSH Terms]' for m in mesh_terms[:4])
            clauses.append(f"({mesh_clause})")
        if terms:
            tiab_clause = " AND ".join(f'"{t}"[Title/Abstract]' for t in terms[:6])
            clauses.append(f"({tiab_clause})")

        base = " OR ".join(clauses) if len(clauses) == 2 else (clauses[0] if clauses else "")
        if not base:
            return ""

        ev_map = {
            EvidenceLevel.GUIDELINE: '("Practice Guideline"[Publication Type] OR "Guideline"[Publication Type])',
            EvidenceLevel.META_ANALYSIS: '("Meta-Analysis"[Publication Type] OR "Systematic Review"[Publication Type])',
            EvidenceLevel.RCT: '"Randomized Controlled Trial"[Publication Type]',
        }
        ev_clauses = [ev_map[e] for e in ev_levels if e in ev_map]
        combined = f"({base}) AND ({' OR '.join(ev_clauses)})" if ev_clauses else base
        # Exclude pure animal studies while keeping brand-new unindexed human articles
        return f'({combined}) NOT ("Animals"[MeSH Terms] NOT "Humans"[MeSH Terms])'
