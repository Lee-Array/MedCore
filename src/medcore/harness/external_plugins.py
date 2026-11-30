from __future__ import annotations

from typing import Any

import httpx

from medcore.harness.registry import PluginRegistry
from medcore.harness.types import PluginInfo, ToolResult, ToolSpec

CLINICAL_TRIALS_API = "https://clinicaltrials.gov/api/v2/studies"
OPENFDA_DRUG_LABEL_API = "https://api.fda.gov/drug/label.json"


async def _clinical_trials_search_handler(args: dict[str, Any], _ctx: dict[str, Any]) -> ToolResult:
    query = str(args.get("query", "")).strip()
    limit = min(max(int(args.get("limit", 5)), 1), 10)
    status = str(args.get("status", "")).strip()

    if not query:
        return ToolResult(
            tool="clinical_trials.search",
            plugin_id="clinical_trials",
            status="skipped",
            summary="未提供临床试验检索词",
        )

    params: dict[str, Any] = {
        "query.term": query,
        "pageSize": limit,
        "format": "json",
    }
    if status:
        params["filter.overallStatus"] = status

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(CLINICAL_TRIALS_API, params=params)
        resp.raise_for_status()
        payload = resp.json()

    studies = payload.get("studies") or []
    items: list[dict[str, Any]] = []
    for st in studies:
        proto = st.get("protocolSection") or {}
        ident = proto.get("identificationModule") or {}
        st_mod = proto.get("statusModule") or {}
        design = proto.get("designModule") or {}
        arms = proto.get("armsInterventionsModule") or {}
        interventions = [
            iv.get("name", "") for iv in (arms.get("interventions") or []) if iv.get("name")
        ][:4]
        items.append(
            {
                "nct_id": ident.get("nctId", ""),
                "title": ident.get("briefTitle") or ident.get("officialTitle") or "",
                "status": st_mod.get("overallStatus", ""),
                "phases": design.get("phases") or [],
                "interventions": interventions,
                "url": f"https://clinicaltrials.gov/study/{ident.get('nctId', '')}",
            }
        )

    if not items:
        return ToolResult(
            tool="clinical_trials.search",
            plugin_id="clinical_trials",
            status="ok",
            summary=f"ClinicalTrials.gov 未检索到与「{query}」匹配的临床试验",
            input={"query": query, "limit": limit},
            data={"studies": []},
        )

    nct_preview = ", ".join(x["nct_id"] for x in items[:3] if x["nct_id"])
    return ToolResult(
        tool="clinical_trials.search",
        plugin_id="clinical_trials",
        status="ok",
        summary=f"检索到 {len(items)} 项 ClinicalTrials.gov 试验（{nct_preview}）",
        input={"query": query, "limit": limit},
        data={"studies": items},
    )


async def _openfda_drug_label_handler(args: dict[str, Any], _ctx: dict[str, Any]) -> ToolResult:
    drug_name = str(args.get("drug_name", "")).strip()
    limit = min(max(int(args.get("limit", 2)), 1), 5)

    if not drug_name:
        return ToolResult(
            tool="openfda.drug_label",
            plugin_id="openfda",
            status="skipped",
            summary="未提供英文药品通用名或商品名",
        )

    search_expr = f'openfda.generic_name:"{drug_name}" OR openfda.brand_name:"{drug_name}"'
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            OPENFDA_DRUG_LABEL_API,
            params={"search": search_expr, "limit": limit},
        )
        if resp.status_code == 404:
            return ToolResult(
                tool="openfda.drug_label",
                plugin_id="openfda",
                status="ok",
                summary=f"OpenFDA 未检索到药品「{drug_name}」的官方说明书记录",
                input={"drug_name": drug_name},
                data={"labels": []},
            )
        resp.raise_for_status()
        payload = resp.json()

    results = payload.get("results") or []
    labels: list[dict[str, Any]] = []
    for r in results:
        ofda = r.get("openfda") or {}
        labels.append(
            {
                "brand_name": (ofda.get("brand_name") or [""])[0],
                "generic_name": (ofda.get("generic_name") or [drug_name])[0],
                "indications_and_usage": (" ".join(r.get("indications_and_usage") or []))[:500],
                "boxed_warning": (" ".join(r.get("boxed_warning") or []))[:500],
                "contraindications": (" ".join(r.get("contraindications") or []))[:400],
                "adverse_reactions": (" ".join(r.get("adverse_reactions") or []))[:400],
            }
        )

    has_box = any(bool(x["boxed_warning"]) for x in labels)
    box_note = "（含黑框警告）" if has_box else ""
    return ToolResult(
        tool="openfda.drug_label",
        plugin_id="openfda",
        status="ok",
        summary=f"已获取 {drug_name} 的 OpenFDA 药品说明书 {len(labels)} 份{box_note}",
        input={"drug_name": drug_name},
        data={"labels": labels},
    )


def register_external_medical_plugins(registry: PluginRegistry) -> None:
    """Register ClinicalTrials.gov and OpenFDA plugins into the MedCore registry."""
    registry.register_plugin(
        PluginInfo(
            id="clinical_trials",
            name="ClinicalTrials.gov 临床试验库",
            version="1.0.0",
            description="实时检索全球在研与已完成临床试验（NCT 编号、分期、招募状态、干预方案）。",
            category="retrieval",
            source="builtin",
            enabled=True,
            tools=[
                ToolSpec(
                    name="clinical_trials.search",
                    plugin_id="clinical_trials",
                    title="检索在研/已完成临床试验",
                    description="当用户询问某疾病或药物的最新临床试验、NCT 编号、在研管线或招募状态时调用（query 建议使用英文）。",
                    parameters={
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "英文检索关键词，例如 'septic shock norepinephrine'"},
                            "status": {
                                "type": "string",
                                "description": "可选过滤状态，如 RECRUITING, COMPLETED",
                            },
                            "limit": {"type": "integer", "default": 5},
                        },
                        "required": ["query"],
                    },
                )
            ],
        ),
        handlers={"clinical_trials.search": _clinical_trials_search_handler},
    )

    registry.register_plugin(
        PluginInfo(
            id="openfda",
            name="OpenFDA 药品说明书与安全警报",
            version="1.0.0",
            description="实时查询 FDA 官方药品说明书、黑框警告、禁忌证与不良反应。",
            category="retrieval",
            source="builtin",
            enabled=True,
            tools=[
                ToolSpec(
                    name="openfda.drug_label",
                    plugin_id="openfda",
                    title="查询 FDA 药品说明书与黑框警告",
                    description="当用户询问具体药物的禁忌证、不良反应、黑框警告或 FDA 批准适应症时调用（drug_name 需用英文通用名）。",
                    parameters={
                        "type": "object",
                        "properties": {
                            "drug_name": {"type": "string", "description": "英文药品名，例如 'vancomycin' 或 'amoxicillin'"},
                            "limit": {"type": "integer", "default": 2},
                        },
                        "required": ["drug_name"],
                    },
                )
            ],
        ),
        handlers={"openfda.drug_label": _openfda_drug_label_handler},
    )
