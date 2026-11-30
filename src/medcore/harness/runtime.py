from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from typing import Any

import httpx

from medcore.core.context_manager import ContextManager
from medcore.db.workspace_store import MemoryRecord, WorkspaceStore
from medcore.harness.registry import PluginRegistry, SkillLoader
from medcore.harness.types import HarnessEvent, RunRequest, SkillInfo, ToolResult
from medcore.retrieval.service import RetrievalService
from medcore.schemas.pubmed import EvidenceLevel, RetrievedHit, SearchResponse

CLINICAL_SYSTEM_PROMPT = """你是一名资深循证医学临床研究助手（MedCore），服务对象为临床医生与医学科研人员。
请严格基于提供的【循证检索文献】、【临床插件工具结果】以及【对话上下文/医生长期记忆】回答问题，并遵守以下硬规范：
1. 严禁编造任何文献、数据或 PMID。所有核心结论必须标注引用编号，格式为 [1] 或 [1][2]，并在关键证据处附带 (PMID: 12345678)。
2. 优先突出高证据等级文献（临床指南/共识 > Meta分析/系统评价 > RCT > 队列研究），并注明发表年份与期刊。
3. 使用专业、简洁、结构化的中文医学表达，按「核心循证结论」「关键研究证据」「临床应用与局限性」组织内容（若已加载特定临床 Skill SOP，则优先遵循 Skill 的结构要求）。
4. 如果本次检索库暂无直接相关文献，请先明确提示「当前本地/在线检索未命中直接对应文献，以下基于常规临床医学共识供参考」，再给出清晰、准确、安全的临床要点，且严禁编造任何 PMID 或引用编号。"""

EVIDENCE_LABELS_ZH: dict[EvidenceLevel, str] = {
    EvidenceLevel.GUIDELINE: "临床指南/共识",
    EvidenceLevel.META_ANALYSIS: "Meta分析/系统评价",
    EvidenceLevel.RCT: "随机对照试验 (RCT)",
    EvidenceLevel.OBSERVATIONAL: "观察性/队列研究",
    EvidenceLevel.REVIEW: "综述",
    EvidenceLevel.CASE_REPORT: "病例报告",
    EvidenceLevel.OTHER: "临床研究",
}


def _extract_key_sentence(abstract: str) -> str:
    if not abstract:
        return "（该文献在 PubMed 未提供结构化摘要，建议点击引用角标查看原文链接。）"

    for label in ("CONCLUSIONS?:", "INTERPRETATION:", "RESULTS?:", "FINDINGS:"):
        m = re.search(rf"(?:^|\n){label}\s*(.+?)(?=\n[A-Z ]+:|\Z)", abstract, flags=re.IGNORECASE | re.DOTALL)
        if m:
            snippet = " ".join(m.group(1).split())
            return snippet[:320] + ("..." if len(snippet) > 320 else "")

    compact = " ".join(abstract.split())
    return compact[:280] + ("..." if len(compact) > 280 else "")


def _build_evidence_context(hits: list[RetrievedHit]) -> str:
    blocks: list[str] = []
    for h in hits:
        art = h.article
        ev_zh = EVIDENCE_LABELS_ZH.get(art.evidence_level, art.evidence_level.value)
        blocks.append(
            f"[{h.citation_id}] PMID: {art.pmid} | Year: {art.pub_year or 'N/A'} | "
            f"Evidence: {ev_zh} | Journal: {art.journal_iso or art.journal}\n"
            f"Title: {art.title}\n"
            f"Abstract: {art.abstract[:1200] if art.abstract else 'N/A'}"
        )
    return "\n\n".join(blocks)


def _build_extractive_brief(
    query: str,
    hits: list[RetrievedHit],
    tool_results: list[ToolResult],
    matched_skills: list[SkillInfo],
    was_rewritten: bool = False,
    rewritten_query: str = "",
) -> str:
    lines: list[str] = []

    if matched_skills:
        skill_names = "、".join(s.name for s in matched_skills)
        lines.append(f"> 已加载医学 Skill SOP：**{skill_names}**\n")

    calc_summaries = [tr.summary for tr in tool_results if tr.plugin_id == "clinical_calculator" and tr.summary]
    if calc_summaries:
        lines.append("### 临床工具计算结果\n")
        for s in calc_summaries:
            lines.append(f"> {s}\n")

    if not hits:
        lines.append("### 未检索到符合条件的临床文献\n")
        lines.append(
            f"针对 **「{query}」**，当前本地库及过滤条件下未命中足够文献。\n\n"
            "- 建议开启 **「PubMed 实时」** 重新检索；\n"
            "- 或放宽年份 / 证据等级筛选条件后重试。"
        )
        return "\n".join(lines)

    top = hits[0]
    ev_counts: dict[str, int] = {}
    for h in hits:
        label = EVIDENCE_LABELS_ZH.get(h.article.evidence_level, "临床研究")
        ev_counts[label] = ev_counts.get(label, 0) + 1
    ev_summary = "、".join(f"{k} {v} 篇" for k, v in ev_counts.items())

    lines.append("### 核心循证检索概览\n")
    if was_rewritten:
        lines.append(f"> 已结合本对话上文将追问补全为：`{rewritten_query}`\n")
    lines.append(
        f"针对 **「{query}」**，系统经循证分级、时效性及顶刊加权后共筛出 **{len(hits)} 篇**核心人类临床文献"
        f"（涵盖：{ev_summary}）。最高权重证据来自 **{top.article.pub_year or '近年'}** 年发表于 "
        f"*{top.article.journal_iso or top.article.journal}* 的研究 [{top.citation_id}] (PMID: {top.article.pmid})。\n"
    )

    lines.append("### 关键临床证据要点\n")
    for h in hits[:6]:
        art = h.article
        ev_zh = EVIDENCE_LABELS_ZH.get(art.evidence_level, "临床研究")
        key_finding = _extract_key_sentence(art.abstract)
        lines.append(
            f"- **[{h.citation_id}] {art.title}**  \n"
            f"  *{art.journal_iso or art.journal}* · {art.pub_year or '-'} · `{ev_zh}` · PMID: {art.pmid}  \n"
            f"  > 摘要核心发现：{key_finding}\n"
        )

    lines.append("### 临床核验与使用说明\n")
    lines.append(
        "- 点击正文中任意 **`[1]` `[2]`** 引用角标，可在右侧证据抽屉查看完整结构化摘要、MeSH 主题词及 PubMed 原文。\n"
        "- 当前未配置外部大模型 Key，以上为**零幻觉循证摘要直出模式**；在 `.env` 配置 DeepSeek / Qwen 等 LLM Key 后，将自动升级为深度多轮中文循证综述。"
    )
    return "\n".join(lines)


def _chunk_text(text: str, size: int = 48) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)]


class MedCoreHarness:
    """
    Channel-agnostic vertical medical Agent Harness:
      - Unified RunRequest -> AsyncIterator[HarnessEvent]
      - Dynamic Plugin & Tool execution (with optional LLM function-calling planning)
      - Progressive Markdown Skill loading
      - Mandatory PMID Citation Verification Guardrail Hook
    """

    def __init__(
        self,
        retrieval: RetrievalService,
        workspace: WorkspaceStore,
        plugins: PluginRegistry,
        skills: SkillLoader,
        context_manager: ContextManager | None = None,
    ) -> None:
        self.retrieval = retrieval
        self.workspace = workspace
        self.plugins = plugins
        self.skills = skills
        self.context = context_manager or ContextManager(retrieval.settings)

    async def run(self, req: RunRequest) -> AsyncIterator[HarnessEvent]:
        # 1. Load or create user-scoped conversation + history
        existing_detail = (
            self.workspace.get_conversation(req.conversation_id, user_id=req.user_id)
            if req.conversation_id
            else None
        )
        prior_messages = existing_detail.messages if existing_detail else []

        if existing_detail is not None:
            conv_id = existing_detail.conversation.id
            conv_title = existing_detail.conversation.title
        else:
            created = self.workspace.create_conversation(
                title=req.query,
                user_id=req.user_id,
                module="literature_qa",
            )
            conv_id = created.id
            conv_title = created.title

        # 2. Load per-user long-term memories & auto-capture explicit preferences
        memories = self.workspace.list_memories(user_id=req.user_id, limit=20)
        if req.user_id != "guest":
            for cat, mem_text in self.context.extract_memory_candidates(req.query):
                saved_mem = self.workspace.add_memory(
                    user_id=req.user_id,
                    content=mem_text,
                    category=cat,
                    source="auto",
                )
                if all(m.id != saved_mem.id for m in memories):
                    memories.insert(0, saved_mem)
                    yield HarnessEvent(
                        event="tool_call",
                        data={
                            "tool": "memory.save",
                            "plugin_id": "memory",
                            "status": "ok",
                            "summary": f"已记住你的长期偏好：{saved_mem.content}",
                        },
                    )

        self.workspace.add_message(conversation_id=conv_id, role="user", content=req.query)
        yield HarnessEvent(event="conversation", data={"conversation_id": conv_id, "title": conv_title})

        # 3. Short-term multi-turn coreference resolution
        resolved_query, was_rewritten = await self.context.resolve_standalone_query(
            query=req.query,
            history=prior_messages,
            memories=memories,
        )
        yield HarnessEvent(
            event="context",
            data={
                "history_turns": len(prior_messages) // 2,
                "memories_count": len(memories),
                "was_rewritten": was_rewritten,
                "resolved_query": resolved_query,
            },
        )
        if was_rewritten:
            yield HarnessEvent(
                event="thinking",
                data={"step": "context_rewrite", "message": f"结合前序对话将追问补全为：{resolved_query}"},
            )

        # 4. Progressive Skill matching (Markdown clinical SOPs)
        matched_skills = self.skills.match_skills(req.query, allowed_skills=req.enabled_skills)
        for sk in matched_skills:
            yield HarnessEvent(
                event="skill_loaded",
                data={
                    "skill_id": sk.id,
                    "name": sk.name,
                    "description": sk.description,
                    "tags": sk.tags,
                },
            )

        tool_results: list[ToolResult] = []
        runtime_ctx: dict[str, Any] = {
            "retrieval": self.retrieval,
            "workspace": self.workspace,
            "user_id": req.user_id,
            "top_k": req.top_k,
            "filters": req.filters,
            "live_backfill": req.live_backfill,
        }

        # 5. Deterministic clinical calculator plugin execution (zero arithmetic hallucination)
        if self.plugins.is_plugin_enabled("clinical_calculator", req.enabled_plugins):
            calc_res = await self.plugins.invoke(
                "clinical_calculator.auto_detect",
                arguments={"query": req.query},
                context=runtime_ctx,
            )
            if calc_res.status == "ok" and calc_res.summary:
                tool_results.append(calc_res)
                yield HarnessEvent(
                    event="tool_call",
                    data={
                        "tool": calc_res.tool,
                        "plugin_id": calc_res.plugin_id,
                        "status": calc_res.status,
                        "summary": calc_res.summary,
                        "input": calc_res.input,
                        "duration_ms": calc_res.duration_ms,
                    },
                )
                yield HarnessEvent(event="tool_result", data=calc_res.model_dump(mode="json"))

        # 6. Precision Evidence Retrieval via registered PubMed plugin
        search_res: SearchResponse | None = None
        if self.plugins.is_plugin_enabled("pubmed_evidence", req.enabled_plugins):
            yield HarnessEvent(
                event="status",
                data={"stage": "retrieving", "message": "正在解析医学检索式并执行循证混合检索..."},
            )
            yield HarnessEvent(
                event="tool_call",
                data={
                    "tool": "pubmed_evidence.search",
                    "plugin_id": "pubmed_evidence",
                    "status": "running",
                    "summary": f"检索 PubMed 循证文献：{resolved_query[:60]}",
                    "input": {"query": resolved_query, "top_k": req.top_k, "live_backfill": req.live_backfill},
                },
            )
            retrieval_res = await self.plugins.invoke(
                "pubmed_evidence.search",
                arguments={
                    "query": resolved_query,
                    "top_k": req.top_k,
                    "live_backfill": req.live_backfill,
                },
                context=runtime_ctx,
            )
            if retrieval_res.status == "error":
                yield HarnessEvent(event="error", data={"message": retrieval_res.summary})
                return

            tool_results.append(retrieval_res)
            yield HarnessEvent(
                event="tool_result",
                data={
                    "tool": retrieval_res.tool,
                    "plugin_id": retrieval_res.plugin_id,
                    "status": retrieval_res.status,
                    "summary": retrieval_res.summary,
                    "duration_ms": retrieval_res.duration_ms,
                },
            )
            search_res = runtime_ctx.get("last_search_response")

        plan_dict = search_res.plan.model_dump(mode="json") if search_res else None
        hits = search_res.hits if search_res else []
        hits_dicts = [h.model_dump(mode="json") for h in hits]

        if plan_dict:
            yield HarnessEvent(event="plan", data=plan_dict)
        if search_res:
            yield HarnessEvent(
                event="citations",
                data={
                    "hits": hits_dicts,
                    "total_candidates": search_res.total_candidates,
                    "live_backfill_count": search_res.live_backfill_count,
                },
            )

        # 7. Synthesize answer (LLM streaming with Skill + Memory + Tools, or zero-hallucination extractive fallback)
        settings = self.retrieval.settings
        full_text_parts: list[str] = []
        synthesis_mode = "evidence_extractive"

        if settings.has_llm:
            synthesis_mode = "llm"
            status_msg = (
                f"正在结合上下文与 {len(hits)} 篇循证文献生成临床综述..."
                if hits
                else "当前库未命中直接相关文献，正在基于标准临床医学共识生成参考回答..."
            )
            yield HarnessEvent(event="status", data={"stage": "generating", "message": status_msg})
            try:
                history_window = self.context.compact_history(prior_messages)
                async for chunk in self._stream_llm_synthesis(
                    query=req.query,
                    hits=hits,
                    history_window=history_window,
                    memories=memories,
                    tool_results=tool_results,
                    matched_skills=matched_skills,
                ):
                    full_text_parts.append(chunk)
                    yield HarnessEvent(event="delta", data={"text": chunk})
            except Exception:
                synthesis_mode = "evidence_extractive"
                full_text_parts.clear()
                fallback_text = (
                    "> 提示：外部 LLM 接口暂时不可用，已自动切换为循证摘要直出模式。\n\n"
                    + _build_extractive_brief(
                        req.query, hits, tool_results, matched_skills, was_rewritten, resolved_query
                    )
                )
                for chunk in _chunk_text(fallback_text, size=48):
                    full_text_parts.append(chunk)
                    yield HarnessEvent(event="delta", data={"text": chunk})
                    await asyncio.sleep(0.01)
        else:
            yield HarnessEvent(event="status", data={"stage": "generating", "message": "正在整理循证医学证据摘要..."})
            brief = _build_extractive_brief(
                query=req.query,
                hits=hits,
                tool_results=tool_results,
                matched_skills=matched_skills,
                was_rewritten=was_rewritten,
                rewritten_query=resolved_query,
            )
            for chunk in _chunk_text(brief, size=48):
                full_text_parts.append(chunk)
                yield HarnessEvent(event="delta", data={"text": chunk})
                await asyncio.sleep(0.01)

        answer_text = "".join(full_text_parts)

        # 8. Mandatory Guardrail Hook: PMID Citation Verification
        allowed_pmids = [h.article.pmid for h in hits]
        verification = self.retrieval.verify_citations(answer_text=answer_text, allowed_pmids=allowed_pmids)
        verification_dict = verification.model_dump(mode="json")

        saved_msg = self.workspace.add_message(
            conversation_id=conv_id,
            role="assistant",
            content=answer_text,
            plan=plan_dict,
            citations=hits_dicts,
            verification=verification_dict,
            synthesis_mode=synthesis_mode,
        )

        yield HarnessEvent(event="verified", data={**verification_dict, "synthesis_mode": synthesis_mode})
        yield HarnessEvent(event="done", data={"conversation_id": conv_id, "message_id": saved_msg.id})

    async def _stream_llm_synthesis(
        self,
        query: str,
        hits: list[RetrievedHit],
        history_window: list[dict[str, str]],
        memories: list[MemoryRecord],
        tool_results: list[ToolResult],
        matched_skills: list[SkillInfo],
    ) -> AsyncIterator[str]:
        settings = self.retrieval.settings
        url = f"{settings.llm_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {settings.llm_api_key}",
            "Content-Type": "application/json",
        }

        evidence_ctx = _build_evidence_context(hits) or "（本次检索未命中直接对应的 PubMed 文献）"
        mem_block = self.context.format_memories_for_prompt(memories)

        skill_block = ""
        if matched_skills:
            parts = [f"### Skill: {s.name}\n{s.instructions}" for s in matched_skills]
            skill_block = "【已激活临床 Skill SOP（请严格遵循其结构与临床要点）】\n" + "\n\n".join(parts)

        calc_lines = [tr.summary for tr in tool_results if tr.plugin_id == "clinical_calculator" and tr.summary]
        tool_block = ("\n\n【临床工具计算结果】\n" + "\n".join(f"- {x}" for x in calc_lines)) if calc_lines else ""

        system_sections = [CLINICAL_SYSTEM_PROMPT]
        if skill_block:
            system_sections.append(skill_block)
        if mem_block:
            system_sections.append(mem_block)

        messages: list[dict[str, str]] = [{"role": "system", "content": "\n\n".join(system_sections)}]
        messages.extend(history_window)
        messages.append(
            {
                "role": "user",
                "content": f"【当前临床问题】\n{query}{tool_block}\n\n【循证检索文献】\n{evidence_ctx}",
            }
        )

        payload = {
            "model": settings.llm_model,
            "temperature": 0.2,
            "stream": True,
            "messages": messages,
        }

        async with httpx.AsyncClient(timeout=90.0) as client:
            async with client.stream("POST", url, headers=headers, json=payload) as resp:
                resp.raise_for_status()
                async for raw_line in resp.aiter_lines():
                    line = raw_line.strip()
                    if not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk_json = json.loads(data_str)
                        delta = chunk_json["choices"][0].get("delta", {}).get("content")
                        if delta:
                            yield str(delta)
                    except (ValueError, KeyError, IndexError):
                        continue
