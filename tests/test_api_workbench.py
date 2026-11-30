from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from medcore.api.app import create_app
from medcore.schemas.pubmed import EvidenceLevel, JournalTier, PubMedArticle


def test_workbench_end_to_end_sse_conversations_bookmarks_and_exports(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("MEDCORE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setenv("MEDCORE_SQLITE_PATH", str(tmp_path / "pubmed.db"))
    monkeypatch.setenv("MEDCORE_LLM_BASE_URL", "")
    monkeypatch.setenv("MEDCORE_LLM_API_KEY", "")

    app = create_app()
    retrieval = app.state.retrieval

    # Seed realistic clinical articles (including 1 Guideline and 1 Epub Ahead of Print)
    retrieval.store.upsert_articles(
        [
            PubMedArticle(
                pmid="38032683",
                doi="10.1164/rccm.202311-2011ST",
                title="An Update on Management of Adult Patients with Acute Respiratory Distress Syndrome: ATS Guideline",
                abstract="CONCLUSIONS: We recommend lung-protective mechanical ventilation with low tidal volumes in ARDS.",
                journal="American Journal of Respiratory and Critical Care Medicine",
                journal_iso="Am J Respir Crit Care Med",
                pub_year=2024,
                authors=["Qadir N", "Sahetya S"],
                pub_types=["Practice Guideline"],
                mesh_terms=["Humans", "Respiratory Distress Syndrome", "Respiration, Artificial"],
                evidence_level=EvidenceLevel.GUIDELINE,
                journal_tier=JournalTier.TOP_SPECIALTY,
                source="pubmed",
                raw_url="https://pubmed.ncbi.nlm.nih.gov/38032683/",
            ),
            PubMedArticle(
                pmid="42999001",
                title="Early Vasopressin in Septic Shock: Online First Trial",
                abstract="RESULTS: Early vasopressin reduced norepinephrine dose in septic shock.",
                journal="Intensive Care Medicine",
                journal_iso="Intensive Care Med",
                pub_year=2026,
                authors=["Chen L"],
                pub_types=["Randomized Controlled Trial"],
                mesh_terms=["Humans", "Shock, Septic"],
                evidence_level=EvidenceLevel.RCT,
                journal_tier=JournalTier.TOP_SPECIALTY,
                source="epub_ahead",
                raw_url="https://pubmed.ncbi.nlm.nih.gov/42999001/",
            ),
        ]
    )

    client = TestClient(app)

    # 1. Health check
    h = client.get("/health")
    assert h.status_code == 200
    h_data = h.json()
    assert h_data["corpus_size"] == 2
    assert h_data["guideline_count"] == 1
    assert h_data["epub_count"] == 1

    # 2. Browse articles by source & evidence_level
    epub_res = client.get("/v1/articles", params={"source": "epub_ahead"})
    assert epub_res.status_code == 200
    assert epub_res.json()["total"] == 1
    assert epub_res.json()["items"][0]["pmid"] == "42999001"

    # 3. Stream SSE evidence-based clinical QA
    events: list[tuple[str, dict]] = []
    with client.stream(
        "POST",
        "/v1/chat/stream",
        json={
            "query": "急性呼吸窘迫综合征 ARDS 机械通气指南",
            "top_k": 5,
            "live_backfill": False,
        },
    ) as resp:
        assert resp.status_code == 200
        current_event = ""
        for line in resp.iter_lines():
            if line.startswith("event:"):
                current_event = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                payload = json.loads(line.split(":", 1)[1].strip())
                events.append((current_event, payload))

    event_names = [e[0] for e in events]
    assert "conversation" in event_names
    assert "plan" in event_names
    assert "citations" in event_names
    assert "delta" in event_names
    assert "verified" in event_names
    assert "done" in event_names

    verified_payload = next(p for name, p in events if name == "verified")
    assert verified_payload["is_clean"] is True
    assert "38032683" in verified_payload["valid_pmids"]

    conv_id = next(p["conversation_id"] for name, p in events if name == "conversation")

    # 4. Conversation persistence & Markdown export
    convs = client.get("/v1/conversations").json()
    assert len(convs) == 1
    assert convs[0]["id"] == conv_id
    assert convs[0]["message_count"] == 2

    md_resp = client.get(f"/v1/conversations/{conv_id}/export/markdown")
    assert md_resp.status_code == 200
    assert "38032683" in md_resp.text

    # 5. Bookmark & EndNote RIS export
    bm = client.post("/v1/bookmarks", json={"pmid": "38032683", "note": "ARDS核心指南", "tags": ["ICU", "ARDS"]})
    assert bm.status_code == 200
    bm_list = client.get("/v1/bookmarks").json()
    assert len(bm_list) == 1
    assert bm_list[0]["article"]["pmid"] == "38032683"

    ris_resp = client.post("/v1/export/ris", json={"pmids": ["38032683"]})
    assert ris_resp.status_code == 200
    assert "TY  - JOUR" in ris_resp.text
    assert "AN  - 38032683" in ris_resp.text

    # 6. Delete bookmark & conversation
    assert client.delete("/v1/bookmarks/38032683").json()["removed"] is True
    assert client.delete(f"/v1/conversations/{conv_id}").json()["deleted"] is True
