from __future__ import annotations

import io
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from medcore.api.app import create_app
from medcore.schemas.pubmed import EvidenceLevel, JournalTier, PubMedArticle
from medcore.tools.biostats_engine import SAMPLE_SEPSIS_CSV, analyze_clinical_csv


def test_biostats_table1_and_forest_svg() -> None:
    res = analyze_clinical_csv(SAMPLE_SEPSIS_CSV, group_col="group")
    assert res["n_total"] == 24
    assert len(res["groups"]) == 2
    assert len(res["table1"]) >= 6
    assert "<svg" in res["forest_plot_svg"]
    assert "Standardized Mean Difference" in res["forest_plot_svg"]
    # Lactate & ICU LOS should differ significantly between Early_NE and Standard in sample data
    lactate_row = next(r for r in res["table1"] if "lactate_mmol" in r["variable"])
    assert lactate_row["p_value"] < 0.05


def test_biostats_and_docx_pptx_export_endpoints(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MEDCORE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setenv("MEDCORE_SQLITE_PATH", str(tmp_path / "pubmed.db"))
    monkeypatch.setenv("MEDCORE_LLM_BASE_URL", "")
    monkeypatch.setenv("MEDCORE_LLM_API_KEY", "")

    app = create_app()
    app.state.retrieval.store.upsert_articles(
        [
            PubMedArticle(
                pmid="35271808",
                doi="10.1016/S2352-3026(22)00040-0",
                title="RePHILL trauma hemorrhagic shock trial",
                abstract="RESULTS: Prehospital resuscitation trial.",
                journal_iso="Lancet Haematol",
                pub_year=2022,
                authors=["Crombie N"],
                evidence_level=EvidenceLevel.RCT,
                journal_tier=JournalTier.TOP_SPECIALTY,
            )
        ]
    )

    client = TestClient(app)

    # 1. Biostats sample & analyze
    sample = client.get("/v1/biostats/sample")
    assert sample.status_code == 200
    an = client.post(
        "/v1/biostats/analyze",
        json={"csv_text": sample.json()["csv_text"], "group_col": "group"},
    )
    assert an.status_code == 200
    assert an.json()["n_total"] == 24
    assert "<svg" in an.json()["forest_plot_svg"]

    # 2. Create a conversation & verify Word (.docx) + PowerPoint (.pptx) exports are valid OOXML zips
    conv = app.state.workspace.create_conversation(title="创伤失血性休克综述", user_id="guest")
    app.state.workspace.add_message(conv.id, "user", "创伤失血性休克氨甲环酸 RCT")
    app.state.workspace.add_message(
        conv.id,
        "assistant",
        "### 核心结论\n- RePHILL 试验提供了重要证据 [1]。",
        citations=[{"citation_id": 1, "article": app.state.retrieval.store.get_by_pmids(["35271808"])[0].model_dump(mode="json")}],
    )

    docx_resp = client.get(f"/v1/conversations/{conv.id}/export/docx")
    assert docx_resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(docx_resp.content)) as zf:
        assert "word/document.xml" in zf.namelist()
        xml = zf.read("word/document.xml").decode("utf-8")
        assert "35271808" in xml

    pptx_resp = client.get(f"/v1/conversations/{conv.id}/export/pptx")
    assert pptx_resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(pptx_resp.content)) as zf:
        assert "ppt/presentation.xml" in zf.namelist()
        assert "ppt/slides/slide1.xml" in zf.namelist()
