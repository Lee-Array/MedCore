from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from medcore.api.app import create_app
from medcore.ingestion.openalex_client import _reconstruct_abstract
from medcore.schemas.pubmed import EvidenceLevel, JournalTier, PubMedArticle
from medcore.tools.citation_formatter import format_single_citation


def test_openalex_abstract_reconstruction() -> None:
    inv = {"Early": [0], "norepinephrine": [1], "improves": [2], "survival.": [3]}
    assert _reconstruct_abstract(inv) == "Early norepinephrine improves survival."


def test_citation_formatter_all_styles() -> None:
    art = PubMedArticle(
        pmid="35271808",
        doi="10.1016/S2352-3026(22)00040-0",
        title="Resuscitation with blood products in trauma hemorrhagic shock (RePHILL).",
        journal="The Lancet. Haematology",
        journal_iso="Lancet Haematol",
        pub_year=2022,
        authors=["Crombie N", "Doughty HA", "Bishop JRB", "Desai A"],
        evidence_level=EvidenceLevel.RCT,
        journal_tier=JournalTier.TOP_SPECIALTY,
    )

    vanc = format_single_citation(art, "vancouver", index=1)
    assert vanc.startswith("[1] Crombie N, Doughty HA")
    assert "PMID: 35271808." in vanc

    gb = format_single_citation(art, "gbt7714", index=1)
    assert "[J]. Lancet Haematol, 2022." in gb
    assert "DOI:10.1016/S2352-3026(22)00040-0." in gb

    ama = format_single_citation(art, "ama", index=1)
    assert "et al." in ama
    assert "*Lancet Haematol*" in ama

    bib = format_single_citation(art, "bibtex")
    assert "@article{crombie2022_35271808," in bib
    assert "pmid = {35271808}," in bib

    ris = format_single_citation(art, "ris")
    assert "TY  - JOUR" in ris
    assert "AN  - 35271808" in ris


def test_sources_status_and_citation_format_api(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MEDCORE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setenv("MEDCORE_SQLITE_PATH", str(tmp_path / "pubmed.db"))
    monkeypatch.setenv("MEDCORE_LLM_BASE_URL", "")
    monkeypatch.setenv("MEDCORE_LLM_API_KEY", "")

    app = create_app()
    app.state.retrieval.store.upsert_articles(
        [
            PubMedArticle(
                pmid="35271808",
                pmcid="PMC8994810",
                doi="10.1016/S2352-3026(22)00040-0",
                title="RePHILL trauma resuscitation trial",
                journal_iso="Lancet Haematol",
                pub_year=2022,
                authors=["Crombie N", "Doughty HA"],
                citation_count=180,
                source="europepmc",
            ),
            PubMedArticle(
                pmid="NCT05000001",
                title="[NCT05000001] Phase 3 Sepsis Trial",
                journal_iso="ClinicalTrials.gov",
                pub_year=2025,
                source="clinicaltrials",
            ),
        ]
    )

    client = TestClient(app)

    st = client.get("/v1/sources/status")
    assert st.status_code == 200
    st_data = st.json()
    assert st_data["counts"]["europepmc"] == 1
    assert st_data["counts"]["clinicaltrials"] == 1

    fmt = client.post(
        "/v1/citations/format",
        json={"identifiers": ["35271808"], "style": "gbt7714"},
    )
    assert fmt.status_code == 200
    data = fmt.json()
    assert data["count"] == 1
    assert "[J]. Lancet Haematol, 2022." in data["combined_text"]
