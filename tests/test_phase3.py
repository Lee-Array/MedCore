from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from medcore.api.app import create_app
from medcore.core.pii_guard import sanitize_clinical_pii
from medcore.knowledge.store import LocalKnowledgeStore


def test_pii_guard_redacts_patient_info_but_preserves_clinical_values() -> None:
    raw = (
        "患者姓名：张三，手机号 13812345678，住院号 IP202600889，"
        "血压 80/50，男性 65岁 肌酐 180，请参考 PMID: 34599691"
    )
    res = sanitize_clinical_pii(raw)
    assert res.total_redacted == 3
    assert "张三" not in res.sanitized_text
    assert "13812345678" not in res.sanitized_text
    assert "IP202600889" not in res.sanitized_text
    # Medical values must stay intact
    assert "血压 80/50" in res.sanitized_text
    assert "肌酐 180" in res.sanitized_text
    assert "34599691" in res.sanitized_text


def test_local_knowledge_store_chunk_rag(tmp_path: Path) -> None:
    kb = LocalKnowledgeStore(tmp_path / "kb.db")
    doc = kb.ingest_document(
        title="ICU 脓毒症院内集束化 SOP",
        content=(
            "## 1小时集束化治疗\n"
            "确诊脓毒性休克后，应在1小时内启动广谱抗菌药物，首选去甲肾上腺素维持 MAP >= 65 mmHg。\n\n"
            "## 二线升压药\n"
            "当去甲肾上腺素剂量达到 0.25-0.5 ug/kg/min 仍无法维持目标血压时，建议联合血管加压素。"
        ),
        user_id="doctor_a",
        scope="team",
    )
    assert doc.chunk_count >= 1

    # Team-scoped doc is searchable by another user
    hits = kb.search_chunks(query="脓毒性休克 血管加压素", user_id="doctor_b", top_k=3)
    assert len(hits) >= 1
    assert "血管加压素" in hits[0].content

    assert kb.delete_document(doc.id, user_id="doctor_a") is True


def test_phase3_api_knowledge_feishu_and_mcp_server() -> None:
    app = create_app()
    client = TestClient(app)

    # 1. Knowledge base ingest + search + delete
    ing = client.post(
        "/v1/knowledge/docs",
        json={
            "title": "急诊室过敏性休克抢救流程",
            "content": "过敏性休克首选肾上腺素 0.3-0.5 mg 大腿前外侧肌注，必要时 5-15 分钟重复。",
            "scope": "team",
        },
    )
    assert ing.status_code == 200
    doc_id = ing.json()["id"]

    search_resp = client.get("/v1/knowledge/search", params={"q": "过敏性休克 肾上腺素"})
    assert search_resp.status_code == 200
    assert len(search_resp.json()) >= 1
    assert "肾上腺素" in search_resp.json()[0]["content"]

    client.delete(f"/v1/knowledge/docs/{doc_id}")

    # 2. Feishu URL verification handshake
    feishu = client.post(
        "/v1/channels/feishu/webhook",
        json={"type": "url_verification", "challenge": "medcore-challenge-123"},
    )
    assert feishu.status_code == 200
    assert feishu.json()["challenge"] == "medcore-challenge-123"

    # 3. Reverse MCP Server (POST /mcp)
    init_resp = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init_resp.status_code == 200
    assert init_resp.json()["result"]["serverInfo"]["name"] == "medcore-mcp"

    list_resp = client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    tool_names = {t["name"] for t in list_resp.json()["result"]["tools"]}
    assert {"medcore_search_evidence", "medcore_clinical_calc", "medcore_search_local_knowledge"} <= tool_names

    call_resp = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "medcore_clinical_calc", "arguments": {"query": "血压 80/50"}},
        },
    )
    assert call_resp.status_code == 200
    assert call_resp.json()["result"]["isError"] is False
    assert "60.0" in call_resp.json()["result"]["content"][0]["text"]
