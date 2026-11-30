from __future__ import annotations

from pathlib import Path
from typing import Any

from medcore.harness.external_plugins import register_external_medical_plugins
from medcore.harness.registry import PluginRegistry, SkillLoader
from medcore.harness.types import PluginInfo, ToolResult, ToolSpec
from medcore.retrieval.service import RetrievalService
from medcore.tools.clinical_tools import (
    calculate_bmi,
    calculate_egfr_ckd_epi_2021,
    calculate_map,
    try_run_clinical_calculator,
)


async def _pubmed_search_handler(args: dict[str, Any], ctx: dict[str, Any]) -> ToolResult:
    retrieval: RetrievalService = ctx["retrieval"]
    query = str(args.get("query", "")).strip()
    top_k = int(args.get("top_k", ctx.get("top_k", 8)))
    live_backfill = bool(args.get("live_backfill", ctx.get("live_backfill", True)))
    filters = ctx.get("filters")

    search_res = await retrieval.search(
        query=query,
        top_k=top_k,
        filters=filters,
        live_backfill=live_backfill,
    )
    ctx["last_search_response"] = search_res

    backfill_note = f"（实时回填 {search_res.live_backfill_count} 篇）" if search_res.live_backfill_count else ""
    return ToolResult(
        tool="pubmed_evidence.search",
        plugin_id="pubmed_evidence",
        status="ok",
        summary=f"命中 {len(search_res.hits)} 篇核心循证文献，候选池 {search_res.total_candidates} 篇{backfill_note}",
        input={"query": query, "top_k": top_k, "live_backfill": live_backfill},
        data={
            "hit_count": len(search_res.hits),
            "total_candidates": search_res.total_candidates,
            "live_backfill_count": search_res.live_backfill_count,
            "pmids": [h.article.pmid for h in search_res.hits],
        },
    )


def _clinical_calc_auto_handler(args: dict[str, Any], _ctx: dict[str, Any]) -> ToolResult:
    query = str(args.get("query", ""))
    calc = try_run_clinical_calculator(query)
    if not calc:
        return ToolResult(
            tool="clinical_calculator.auto_detect",
            plugin_id="clinical_calculator",
            status="skipped",
            summary="",
            input={"query": query},
        )
    return ToolResult(
        tool=str(calc["tool"]),
        plugin_id="clinical_calculator",
        status="ok",
        summary=str(calc["summary"]),
        input=dict(calc.get("input", {})),
        data=dict(calc.get("result", {})),
    )


def _clinical_calc_map_handler(args: dict[str, Any], _ctx: dict[str, Any]) -> ToolResult:
    res = calculate_map(sbp=int(args["sbp"]), dbp=int(args["dbp"]))
    return ToolResult(
        tool=res["tool"],
        plugin_id="clinical_calculator",
        status="ok",
        summary=res["summary"],
        input=res["input"],
        data=res["result"],
    )


def _clinical_calc_bmi_handler(args: dict[str, Any], _ctx: dict[str, Any]) -> ToolResult:
    res = calculate_bmi(height_cm=float(args["height_cm"]), weight_kg=float(args["weight_kg"]))
    return ToolResult(
        tool=res["tool"],
        plugin_id="clinical_calculator",
        status="ok",
        summary=res["summary"],
        input=res["input"],
        data=res["result"],
    )


def _clinical_calc_egfr_handler(args: dict[str, Any], _ctx: dict[str, Any]) -> ToolResult:
    res = calculate_egfr_ckd_epi_2021(
        scr_umol_l=float(args["scr_umol_l"]),
        age=int(args["age"]),
        is_female=bool(args.get("is_female", False)),
    )
    return ToolResult(
        tool=res["tool"],
        plugin_id="clinical_calculator",
        status="ok",
        summary=res["summary"],
        input=res["input"],
        data=res["result"],
    )


def _local_knowledge_search_handler(args: dict[str, Any], ctx: dict[str, Any]) -> ToolResult:
    kb = ctx.get("knowledge_store")
    if kb is None:
        return ToolResult(
            tool="local_knowledge.search",
            plugin_id="local_knowledge",
            status="skipped",
            summary="",
        )
    query = str(args.get("query", "")).strip()
    user_id = str(ctx.get("user_id", "guest"))
    top_k = int(args.get("top_k", 4))
    hits = kb.search_chunks(query=query, user_id=user_id, top_k=top_k)
    if not hits:
        return ToolResult(
            tool="local_knowledge.search",
            plugin_id="local_knowledge",
            status="skipped",
            summary="",
            data={"chunks": []},
        )
    titles = list(dict.fromkeys(h.doc_title for h in hits))[:3]
    return ToolResult(
        tool="local_knowledge.search",
        plugin_id="local_knowledge",
        status="ok",
        summary=f"命中 {len(hits)} 条私有/科室指南片段（来源：{'、'.join(titles)}）",
        input={"query": query, "top_k": top_k},
        data={"chunks": [h.model_dump(mode="json") for h in hits]},
    )


def build_default_registry() -> PluginRegistry:
    """Create the default MedCore plugin registry with built-in medical plugins."""
    registry = PluginRegistry()

    registry.register_plugin(
        PluginInfo(
            id="pubmed_evidence",
            name="PubMed 循证检索引擎",
            version="1.0.0",
            description="5 阶段医学混合召回（中文词表/MeSH 改写、BM25+向量、撤稿/动物实验过滤、循证与顶刊加权）。",
            category="retrieval",
            source="builtin",
            enabled=True,
            tools=[
                ToolSpec(
                    name="pubmed_evidence.search",
                    plugin_id="pubmed_evidence",
                    title="循证文献混合检索",
                    description="检索高证据等级人类临床文献（指南、Meta、RCT、队列），支持 PubMed 实时回填。",
                    parameters={
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "独立完整的临床检索问题（中英文均可）"},
                            "top_k": {"type": "integer", "default": 8},
                            "live_backfill": {"type": "boolean", "default": True},
                        },
                        "required": ["query"],
                    },
                )
            ],
        ),
        handlers={"pubmed_evidence.search": _pubmed_search_handler},
    )

    registry.register_plugin(
        PluginInfo(
            id="clinical_calculator",
            name="确定性临床公式计算器",
            version="1.0.0",
            description="零算术幻觉的临床常用公式插件（MAP 平均动脉压、BMI、CKD-EPI 2021 eGFR 肾功能分期）。",
            category="clinical_calc",
            source="builtin",
            enabled=True,
            tools=[
                ToolSpec(
                    name="clinical_calculator.auto_detect",
                    plugin_id="clinical_calculator",
                    title="临床数值自动识别计算",
                    description="自动从临床提问中识别血压、身高体重、肌酐与年龄并执行确定性计算。",
                    parameters={
                        "type": "object",
                        "properties": {"query": {"type": "string"}},
                        "required": ["query"],
                    },
                ),
                ToolSpec(
                    name="clinical_calculator.map",
                    plugin_id="clinical_calculator",
                    title="平均动脉压 (MAP) 计算",
                    description="根据收缩压 SBP 和舒张压 DBP 计算平均动脉压。",
                    parameters={
                        "type": "object",
                        "properties": {
                            "sbp": {"type": "integer"},
                            "dbp": {"type": "integer"},
                        },
                        "required": ["sbp", "dbp"],
                    },
                ),
                ToolSpec(
                    name="clinical_calculator.bmi",
                    plugin_id="clinical_calculator",
                    title="体重指数 (BMI) 计算",
                    description="根据身高(cm)和体重(kg)计算 BMI 及中国成人分类。",
                    parameters={
                        "type": "object",
                        "properties": {
                            "height_cm": {"type": "number"},
                            "weight_kg": {"type": "number"},
                        },
                        "required": ["height_cm", "weight_kg"],
                    },
                ),
                ToolSpec(
                    name="clinical_calculator.egfr",
                    plugin_id="clinical_calculator",
                    title="肾小球滤过率 (CKD-EPI 2021 eGFR) 计算",
                    description="根据血肌酐(µmol/L)、年龄与性别计算 eGFR 及 CKD 分期。",
                    parameters={
                        "type": "object",
                        "properties": {
                            "scr_umol_l": {"type": "number"},
                            "age": {"type": "integer"},
                            "is_female": {"type": "boolean", "default": False},
                        },
                        "required": ["scr_umol_l", "age"],
                    },
                ),
            ],
        ),
        handlers={
            "clinical_calculator.auto_detect": _clinical_calc_auto_handler,
            "clinical_calculator.map": _clinical_calc_map_handler,
            "clinical_calculator.bmi": _clinical_calc_bmi_handler,
            "clinical_calculator.egfr": _clinical_calc_egfr_handler,
        },
    )

    registry.register_plugin(
        PluginInfo(
            id="memory",
            name="医生画像与长期记忆",
            version="1.0.0",
            description="跨会话记住医生专科、研究方向与循证偏好，按用户严格隔离。",
            category="memory",
            source="builtin",
            enabled=True,
            tools=[],
        )
    )

    registry.register_plugin(
        PluginInfo(
            id="local_knowledge",
            name="私有与科室指南知识库 (Chunk RAG)",
            version="1.0.0",
            description="检索医生上传或科室共享的中文指南、院内 SOP 与诊疗常规切片，与 PubMed 联合出证。",
            category="retrieval",
            source="builtin",
            enabled=True,
            tools=[
                ToolSpec(
                    name="local_knowledge.search",
                    plugin_id="local_knowledge",
                    title="检索私有/科室指南切片",
                    description="检索当前用户私有或科室共享的临床指南与 SOP 文档切片。",
                    parameters={
                        "type": "object",
                        "properties": {
                            "query": {"type": "string"},
                            "top_k": {"type": "integer", "default": 4},
                        },
                        "required": ["query"],
                    },
                )
            ],
        ),
        handlers={"local_knowledge.search": _local_knowledge_search_handler},
    )

    register_external_medical_plugins(registry)

    return registry


def build_default_skill_loader(project_root: Path | None = None) -> SkillLoader:
    """Load built-in skills from <repo>/skills and user-local skills from ~/.medcore/skills."""
    root = project_root or Path(__file__).resolve().parents[3]
    search_dirs: list[tuple[Path, str]] = [
        (root / "skills", "builtin"),
        (Path.home() / ".medcore" / "skills", "local"),
    ]
    return SkillLoader(search_dirs=search_dirs)
