from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from medcore.api.app import create_app
from medcore.harness.builtin_plugins import build_default_registry, build_default_skill_loader


@pytest.mark.asyncio
async def test_plugin_registry_and_clinical_calculators() -> None:
    registry = build_default_registry()
    plugins = registry.list_plugins()
    plugin_ids = {p.id for p in plugins}
    assert {"pubmed_evidence", "clinical_calculator", "memory"}.issubset(plugin_ids)

    openai_tools = registry.export_openai_tools()
    tool_names = {t["function"]["name"] for t in openai_tools}
    assert "pubmed_evidence.search" in tool_names
    assert "clinical_calculator.egfr" in tool_names

    # MAP calculation
    res_map = await registry.invoke(
        "clinical_calculator.auto_detect",
        arguments={"query": "患者脓毒性休克 血压 80/50 怎么用去甲肾上腺素"},
    )
    assert res_map.status == "ok"
    assert res_map.tool == "clinical_calculator.map"
    assert res_map.data["map_mmhg"] == 60.0

    # eGFR calculation (CKD-EPI 2021)
    res_egfr = await registry.invoke(
        "clinical_calculator.auto_detect",
        arguments={"query": "男性 65岁 肌酐 180 万古霉素怎么调整剂量"},
    )
    assert res_egfr.status == "ok"
    assert res_egfr.tool == "clinical_calculator.egfr"
    assert res_egfr.data["egfr_ml_min_173m2"] < 45.0

    # Disable plugin
    registry.set_plugin_enabled("clinical_calculator", False)
    assert not registry.is_plugin_enabled("clinical_calculator")


def test_skill_loader_matches_builtin_skills() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    loader = build_default_skill_loader(project_root=repo_root)
    skills = loader.list_skills()
    skill_ids = {s.id for s in skills}
    assert {"sepsis-round", "guideline-compare", "rct-appraisal"}.issubset(skill_ids)

    matched = loader.match_skills("脓毒性休克去甲肾上腺素最新指南")
    matched_ids = [s.id for s in matched]
    assert "sepsis-round" in matched_ids

    explicit = loader.match_skills("@rct-appraisal 请帮我评估这个临床试验")
    assert explicit and explicit[0].id == "rct-appraisal"

    loader.set_skill_enabled("sepsis-round", False)
    matched_after_disable = loader.match_skills("脓毒症休克液体复苏")
    assert all(s.id != "sepsis-round" for s in matched_after_disable)


def test_api_plugins_and_skills_endpoints() -> None:
    app = create_app()
    client = TestClient(app)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["plugin_count"] >= 3
    assert health.json()["skill_count"] >= 3

    plugins_resp = client.get("/v1/plugins")
    assert plugins_resp.status_code == 200
    assert any(p["id"] == "clinical_calculator" for p in plugins_resp.json())

    toggle_resp = client.patch("/v1/plugins/clinical_calculator", json={"enabled": False})
    assert toggle_resp.status_code == 200
    assert toggle_resp.json()["enabled"] is False
    # restore
    client.patch("/v1/plugins/clinical_calculator", json={"enabled": True})

    skills_resp = client.get("/v1/skills")
    assert skills_resp.status_code == 200
    assert any(s["id"] == "sepsis-round" for s in skills_resp.json())

    reload_resp = client.post("/v1/skills/reload")
    assert reload_resp.status_code == 200
    assert len(reload_resp.json()) >= 3
