from pathlib import Path

import pytest

from medcore.config import Settings
from medcore.retrieval.service import create_retrieval_service
from medcore.schemas.pubmed import EvidenceLevel, JournalTier, PubMedArticle


@pytest.mark.asyncio
async def test_ebm_ranking_and_retraction_filter(tmp_path: Path) -> None:
    settings = Settings(
        storage_backend="sqlite",
        sqlite_path=tmp_path / "test_medcore.db",
        llm_base_url="",
        llm_api_key="",
    )
    svc = create_retrieval_service(settings)

    articles = [
        PubMedArticle(
            pmid="10000001",
            title="Case report of norepinephrine in septic shock",
            abstract="Single patient with septic shock treated with norepinephrine.",
            journal="Case Rep Med",
            pub_year=2012,
            pub_types=["Case Reports"],
            mesh_terms=["Shock, Septic", "Norepinephrine"],
            evidence_level=EvidenceLevel.CASE_REPORT,
            journal_tier=JournalTier.STANDARD,
        ),
        PubMedArticle(
            pmid="10000002",
            title="Surviving Sepsis Campaign: International Guidelines for Septic Shock and Norepinephrine",
            abstract="Evidence-based guideline recommending norepinephrine as first-line vasopressor in septic shock.",
            journal="Intensive Care Medicine",
            journal_iso="Intensive Care Med",
            pub_year=2025,
            pub_types=["Practice Guideline"],
            mesh_terms=["Shock, Septic", "Norepinephrine"],
            evidence_level=EvidenceLevel.GUIDELINE,
            journal_tier=JournalTier.TOP_SPECIALTY,
        ),
        PubMedArticle(
            pmid="10000003",
            title="Retracted trial of norepinephrine in septic shock",
            abstract="Septic shock norepinephrine trial that was retracted.",
            journal="Lancet",
            pub_year=2024,
            pub_types=["Retracted Publication"],
            mesh_terms=["Shock, Septic", "Norepinephrine"],
            evidence_level=EvidenceLevel.RCT,
            journal_tier=JournalTier.TOP_GENERAL,
            is_retracted=True,
        ),
    ]
    await svc.ingest_articles(articles)

    # Chinese clinical query -> should translate to EN/MeSH, exclude retracted, and rank Guideline #1
    res = await svc.search("脓毒症休克 去甲肾上腺素", top_k=5)
    assert res.plan.planner_mode == "rule"
    assert "septic shock" in res.plan.english_query.lower()

    returned_pmids = [h.article.pmid for h in res.hits]
    assert "10000003" not in returned_pmids  # Retracted paper must be excluded
    assert returned_pmids[0] == "10000002"   # 2025 Guideline must outrank 2012 Case Report


@pytest.mark.asyncio
async def test_chinese_year_and_evidence_filter_extraction(tmp_path: Path) -> None:
    settings = Settings(
        storage_backend="sqlite",
        sqlite_path=tmp_path / "test_filters.db",
        llm_base_url="",
        llm_api_key="",
    )
    svc = create_retrieval_service(settings)
    await svc.ingest_articles(
        [
            PubMedArticle(
                pmid="20000001",
                title="Early tranexamic acid in trauma hemorrhagic shock randomized trial",
                abstract="Multicenter RCT evaluating tranexamic acid in trauma.",
                journal="Lancet",
                pub_year=2024,
                pub_types=["Randomized Controlled Trial"],
                mesh_terms=["Tranexamic Acid", "Shock, Hemorrhagic"],
                evidence_level=EvidenceLevel.RCT,
                journal_tier=JournalTier.TOP_GENERAL,
            ),
            PubMedArticle(
                pmid="20000002",
                title="Old tranexamic acid trauma study",
                abstract="Trauma hemorrhagic shock tranexamic acid.",
                journal="Lancet",
                pub_year=2018,
                pub_types=["Randomized Controlled Trial"],
                mesh_terms=["Tranexamic Acid", "Shock, Hemorrhagic"],
                evidence_level=EvidenceLevel.RCT,
                journal_tier=JournalTier.TOP_GENERAL,
            ),
        ]
    )

    res = await svc.search("2022年后创伤性休克氨甲环酸最新RCT")
    assert res.plan.filters.year_gte == 2022
    assert EvidenceLevel.RCT in res.plan.filters.evidence_levels
    assert [h.article.pmid for h in res.hits] == ["20000001"]


def test_citation_verification_detects_hallucinated_pmid() -> None:
    svc = create_retrieval_service()
    check = svc.verify_citations(
        answer_text="根据指南 (PMID: 10000002) 和另一篇研究 (PMID: 99999999)...",
        allowed_pmids=["10000002", "10000005"],
    )
    assert check.is_clean is False
    assert check.valid_pmids == ["10000002"]
    assert check.hallucinated_pmids == ["99999999"]


@pytest.mark.asyncio
async def test_humans_only_and_strict_and_precision(tmp_path: Path) -> None:
    from medcore.ingestion.pubmed_client import classify_journal_tier, detect_animal_only

    assert classify_journal_tier("The Lancet. Haematology", "Lancet Haematol") == JournalTier.TOP_SPECIALTY
    assert detect_animal_only(
        mesh_terms=["Animals", "Dogs", "Shock, Hemorrhagic"],
        title="Tranexamic acid in dogs with hemorrhagic shock",
        journal="J Am Vet Med Assoc",
    ) is True

    settings = Settings(
        storage_backend="sqlite",
        sqlite_path=tmp_path / "test_precision.db",
        llm_base_url="",
        llm_api_key="",
    )
    svc = create_retrieval_service(settings)
    await svc.ingest_articles(
        [
            PubMedArticle(
                pmid="39305931",
                title="Tranexamic acid stops hyperfibrinolysis in dogs with hemorrhagic shock",
                abstract="Randomized controlled clinical trial in dogs with trauma hemorrhagic shock.",
                journal="J Am Vet Med Assoc",
                pub_year=2025,
                pub_types=["Randomized Controlled Trial"],
                evidence_level=EvidenceLevel.RCT,
                journal_tier=JournalTier.STANDARD,
                is_animal_only=True,
            ),
            PubMedArticle(
                pmid="40252959",
                title="Norepinephrine versus Dopamine for Septic Shock in Neonates",
                abstract="Septic shock randomized controlled trial.",
                journal="J Pediatr",
                pub_year=2025,
                pub_types=["Randomized Controlled Trial"],
                evidence_level=EvidenceLevel.RCT,
                journal_tier=JournalTier.STANDARD,
            ),
            PubMedArticle(
                pmid="35271808",
                title="Resuscitation in patients with trauma hemorrhagic shock receiving tranexamic acid",
                abstract="Human multicenter RCT in trauma hemorrhagic shock with tranexamic acid.",
                journal="Lancet Haematol",
                pub_year=2022,
                pub_types=["Randomized Controlled Trial"],
                evidence_level=EvidenceLevel.RCT,
                journal_tier=JournalTier.TOP_SPECIALTY,
            ),
        ]
    )

    res = await svc.search("2020年后创伤失血性休克氨甲环酸最新RCT", top_k=5)
    pmids = [h.article.pmid for h in res.hits]
    assert "39305931" not in pmids  # Vet/animal RCT excluded by default
    assert pmids[0] == "35271808"   # Human Lancet Haematol RCT ranks #1 ahead of unrelated Septic Shock
