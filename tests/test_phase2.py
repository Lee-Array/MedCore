from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from medcore.api.app import create_app
from medcore.config import Settings
from medcore.core.context_manager import ContextManager
from medcore.db.workspace_store import ChatMessageRecord, WorkspaceStore
from medcore.harness.builtin_plugins import build_default_registry
from medcore.harness.mcp_bridge import MCPBridge


def test_memory_conflict_supersede_and_trace_persistence(tmp_path: Path) -> None:
    store = WorkspaceStore(tmp_path / "ws.db")

    m1 = store.add_memory(user_id="u1", content="我是心内科医生", category="specialty")
    m2 = store.add_memory(
        user_id="u1",
        content="我是ICU重症医生",
        category="specialty",
        supersede_same_category=True,
    )
    active = store.list_memories(user_id="u1")
    assert len(active) == 1
    assert active[0].id == m2.id
    assert active[0].content == "我是ICU重症医生"

    all_mems = store.list_memories(user_id="u1", include_superseded=True)
    assert any(m.id == m1.id and m.status == "superseded" for m in all_mems)

    # Team-scoped memory is visible across users
    store.add_memory(user_id="admin", content="本科室统一使用 SSC 2021 脓毒症指南", category="fact", scope="team")
    u2_mems = store.list_memories(user_id="u2")
    assert any(m.scope == "team" and "SSC 2021" in m.content for m in u2_mems)

    # Trace & loaded_skills durable persistence on messages
    conv = store.create_conversation(title="测试轨迹持久化", user_id="u1")
    store.add_message(
        conversation_id=conv.id,
        role="assistant",
        content="测试回答",
        trace=[{"id": "tool-1", "kind": "tool", "title": "pubmed_evidence.search", "status": "ok"}],
        loaded_skills=[{"skill_id": "sepsis-round", "name": "ICU 脓毒症循证查房 SOP"}],
    )
    detail = store.get_conversation(conv.id, user_id="u1")
    assert detail is not None
    assert len(detail.messages) == 1
    assert detail.messages[0].trace[0]["title"] == "pubmed_evidence.search"
    assert detail.messages[0].loaded_skills[0]["skill_id"] == "sepsis-round"


@pytest.mark.asyncio
async def test_context_compaction_triggers_on_long_history() -> None:
    settings = Settings(llm_base_url="", llm_api_key="")
    cm = ContextManager(settings)
    msgs = [
        ChatMessageRecord(
            id=f"m{i}",
            conversation_id="c1",
            role="user" if i % 2 == 0 else "assistant",
            content=f"临床讨论轮次 {i}",
            created_at="2026-01-01T00:00:00Z",
        )
        for i in range(12)
    ]
    window, did_compact = await cm.compact_history_with_summary(msgs, recent_turns=4)
    assert did_compact is True
    assert "早期对话临床摘要" in window[0]["content"]
    assert len(window) == 9  # 1 summary + 8 recent messages


def test_external_plugins_and_mcp_bridge(tmp_path: Path) -> None:
    registry = build_default_registry()
    plugin_ids = {p.id for p in registry.list_plugins()}
    assert {"clinical_trials", "openfda"}.issubset(plugin_ids)

    mcp_file = tmp_path / "mcp.json"
    mcp_file.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "hospital-kb": {
                        "url": "http://127.0.0.1:9999/mcp",
                        "enabled": True,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    bridge = MCPBridge(search_paths=[(mcp_file, "project")])
    servers = bridge.list_servers()
    assert len(servers) == 1
    assert servers[0].name == "hospital-kb"
    assert servers[0].transport == "http"


def test_jobs_and_mcp_api_endpoints() -> None:
    app = create_app()
    client = TestClient(app)

    create_resp = client.post(
        "/v1/jobs",
        json={
            "name": "脓毒症顶刊周报",
            "topic": "septic shock",
            "job_type": "epub_radar",
            "interval_minutes": 1440,
        },
    )
    assert create_resp.status_code == 200
    job = create_resp.json()
    job_id = job["id"]

    list_resp = client.get("/v1/jobs")
    assert list_resp.status_code == 200
    assert any(j["id"] == job_id for j in list_resp.json())

    toggle_resp = client.patch(f"/v1/jobs/{job_id}", json={"enabled": False})
    assert toggle_resp.status_code == 200
    assert toggle_resp.json()["enabled"] is False

    runs_resp = client.get(f"/v1/jobs/{job_id}/runs")
    assert runs_resp.status_code == 200
    assert runs_resp.json() == []

    del_resp = client.delete(f"/v1/jobs/{job_id}")
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True

    mcp_resp = client.get("/v1/mcp/servers")
    assert mcp_resp.status_code == 200
