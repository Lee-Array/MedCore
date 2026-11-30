from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from medcore.api.app import create_app
from medcore.schemas.pubmed import EvidenceLevel, JournalTier, PubMedArticle


def _collect_sse(resp) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    current_event = ""
    for line in resp.iter_lines():
        if line.startswith("event:"):
            current_event = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            events.append((current_event, json.loads(line.split(":", 1)[1].strip())))
    return events


def test_multiuser_auth_isolation_memory_and_multiturn_context(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("MEDCORE_STORAGE_BACKEND", "sqlite")
    monkeypatch.setenv("MEDCORE_SQLITE_PATH", str(tmp_path / "pubmed.db"))
    monkeypatch.setenv("MEDCORE_LLM_BASE_URL", "")
    monkeypatch.setenv("MEDCORE_LLM_API_KEY", "")

    app = create_app()
    app.state.retrieval.store.upsert_articles(
        [
            PubMedArticle(
                pmid="39001122",
                title="Early Norepinephrine in Septic Shock: Multicenter RCT",
                abstract="RESULTS: Early norepinephrine targeting MAP >= 65 mmHg improved shock control.",
                journal="Intensive Care Medicine",
                journal_iso="Intensive Care Med",
                pub_year=2025,
                pub_types=["Randomized Controlled Trial"],
                mesh_terms=["Humans", "Shock, Septic", "Norepinephrine"],
                evidence_level=EvidenceLevel.RCT,
                journal_tier=JournalTier.TOP_SPECIALTY,
                raw_url="https://pubmed.ncbi.nlm.nih.gov/39001122/",
            )
        ]
    )

    client = TestClient(app)

    # 1. Register User A (first user -> admin) and User B (regular user)
    reg_a = client.post(
        "/v1/auth/register",
        json={
            "email": "dr.wang@hospital.cn",
            "password": "password123",
            "display_name": "王医生",
            "specialty": "急诊与ICU",
        },
    )
    assert reg_a.status_code == 200
    token_a = reg_a.json()["token"]
    assert reg_a.json()["user"]["role"] == "admin"
    headers_a = {"Authorization": f"Bearer {token_a}"}

    reg_b = client.post(
        "/v1/auth/register",
        json={
            "email": "dr.li@hospital.cn",
            "password": "password456",
            "display_name": "李医生",
            "specialty": "心内科",
        },
    )
    assert reg_b.status_code == 200
    token_b = reg_b.json()["token"]
    assert reg_b.json()["user"]["role"] == "user"
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # 2. User A's initial specialty memory is created & isolated from User B
    mem_a = client.get("/v1/memories", headers=headers_a).json()
    mem_b = client.get("/v1/memories", headers=headers_b).json()
    assert len(mem_a) == 1 and "急诊与ICU" in mem_a[0]["content"]
    assert len(mem_b) == 1 and "心内科" in mem_b[0]["content"]

    # 3. User A asks Turn 1 with explicit preference -> auto-saves memory + creates conversation
    with client.stream(
        "POST",
        "/v1/chat/stream",
        headers=headers_a,
        json={
            "query": "我平时主要看脓毒症休克，去甲肾上腺素最新RCT",
            "live_backfill": False,
        },
    ) as resp1:
        assert resp1.status_code == 200
        ev1 = _collect_sse(resp1)

    conv_id_a = next(p["conversation_id"] for name, p in ev1 if name == "conversation")
    tool_events_1 = [p for name, p in ev1 if name == "tool_call"]
    assert any(t["tool"] == "memory.save" for t in tool_events_1)

    # 4. User A asks Turn 2 follow-up with BP -> triggers coreference rewrite + MAP clinical calculator
    with client.stream(
        "POST",
        "/v1/chat/stream",
        headers=headers_a,
        json={
            "query": "那血压 80/50 怎么处理？",
            "conversation_id": conv_id_a,
            "live_backfill": False,
        },
    ) as resp2:
        assert resp2.status_code == 200
        ev2 = _collect_sse(resp2)

    ctx2 = next(p for name, p in ev2 if name == "context")
    assert ctx2["was_rewritten"] is True
    assert ctx2["history_turns"] == 1
    assert "脓毒症休克" in ctx2["resolved_query"]

    tool_events_2 = [p for name, p in ev2 if name == "tool_call"]
    assert any(t["tool"] == "clinical_calculator.map" for t in tool_events_2)

    # 5. Strict Tenant Isolation: User B cannot see or access User A's conversation or bookmarks
    client.post("/v1/bookmarks", headers=headers_a, json={"pmid": "39001122"})
    assert len(client.get("/v1/conversations", headers=headers_a).json()) == 1
    assert len(client.get("/v1/conversations", headers=headers_b).json()) == 0
    assert client.get(f"/v1/conversations/{conv_id_a}", headers=headers_b).status_code == 404
    assert len(client.get("/v1/bookmarks", headers=headers_b).json()) == 0

    # 6. Admin User Management: User A can list users; User B gets 403
    assert client.get("/v1/admin/users", headers=headers_b).status_code == 403
    users_admin = client.get("/v1/admin/users", headers=headers_a).json()
    assert len(users_admin) == 2

    # 7. Logout revokes session token
    assert client.post("/v1/auth/logout", headers=headers_b).json()["revoked"] is True
    assert client.get("/v1/auth/me", headers=headers_b).status_code == 401
