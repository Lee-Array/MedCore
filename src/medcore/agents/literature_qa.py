from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from typing import Any

import httpx

from medcore.core.context_manager import ContextManager
from medcore.core.stream_protocol import format_sse
from medcore.db.workspace_store import MemoryRecord, WorkspaceStore
from medcore.retrieval.service import RetrievalService
from medcore.schemas.pubmed import EvidenceLevel, RetrievedHit, SearchFilters
from medcore.tools.clinical_tools import try_run_clinical_calculator

CLINICAL_SYSTEM_PROMPT = """你是一名资深循证医学临床研究助手（MedCore），服务对象为临床医生与医学科研人员。
请严格基于提供的【循证检索文献】以及【对话上下文/医生长期记忆】回答问题，并遵守以下硬规范：
1. 严禁编造任何文献、数据或 PMID。所有核心结论必须标注引用编号，格式为 [1] 或 [1][2]，并在关键证据处附带 (PMID: 12345678)。
2. 优先突出高证据等级文献（临床指南/共识 > Meta分析/系统评价 > RCT > 队列研究），并注明发表年份与期刊。
3. 使用专业、简洁、结构化的中文医学表达，按「核心循证结论」「关键研究证据」「临床应用与局限性」组织内容。
4. 如果检索到的文献不足以完全回答问题，请明确指出证据缺口，不要臆测。"""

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
    tool_result: dict[str, Any] | None = None,
    was_rewritten: bool = False,
    rewritten_query: str = "",
) -> str:
    lines: list[str] = []

    if tool_result:
        lines.append("### 临床工具计算结果\n")
        lines.append(f"> {tool_result['summary']}\n")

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


class LiteratureQAAgent:
    """
    Multi-turn, memory-aware, tool-augmented clinical literature QA agent
    with strict per-user isolation.
    """

    def __init__(self, retrieval: RetrievalService, workspace: WorkspaceStore) -> None:
        self._retrieval = retrieval
        self._workspace = workspace
        self._context = ContextManager(retrieval.settings)

    async def stream_answer(
        self,
        query: str,
        user_id: str = "guest",
        conversation_id: str | None = None,
        top_k: int = 8,
        filters: SearchFilters | None = None,
        live_backfill: bool = True,
    ) -> AsyncIterator[str]:
        # 1. Load or create user-scoped conversation + prior history
        existing_detail = (
            self._workspace.get_conversation(conversation_id, user_id=user_id)
            if conversation_id
            else None
        )
        prior_messages = existing_detail.messages if existing_detail else []

        if existing_detail is not None:
            conv_id = existing_detail.conversation.id
            conv_title = existing_detail.conversation.title
        else:
            created = self._workspace.create_conversation(
                title=query,
                user_id=user_id,
                module="literature_qa",
            )
            conv_id = created.id
            conv_title = created.title

        # 2. Load per-user long-term memories & auto-extract explicit preference statements
        memories = self._workspace.list_memories(user_id=user_id, limit=20)
        if user_id != "guest":
            for cat, mem_text in self._context.extract_memory_candidates(query):
                saved_mem = self._workspace.add_memory(
                    user_id=user_id,
                    content=mem_text,
                    category=cat,
                    source="auto",
                )
                if all(m.id != saved_mem.id for m in memories):
                    memories.insert(0, saved_mem)
                    yield format_sse(
                        "tool_call",
                        {
                            "tool": "memory.save",
                            "summary": f"已记住你的长期偏好：{saved_mem.content}",
                        },
                    )

        # Persist current user message
        self._workspace.add_message(conversation_id=conv_id, role="user", content=query)
        yield format_sse("conversation", {"conversation_id": conv_id, "title": conv_title})

        # 3. Short-term multi-turn coreference resolution
        resolved_query, was_rewritten = await self._context.resolve_standalone_query(
            query=query,
            history=prior_messages,
            memories=memories,
        )
        yield format_sse(
            "context",
            {
                "history_turns": len(prior_messages) // 2,
                "memories_count": len(memories),
                "was_rewritten": was_rewritten,
                "resolved_query": resolved_query,
            },
        )

        # 4. Optional deterministic clinical calculator tool
        calc_result = try_run_clinical_calculator(query)
        if calc_result:
            yield format_sse("tool_call", calc_result)

        # 5. Run 5-stage precision medical retrieval
        yield format_sse("status", {"stage": "retrieving", "message": "正在解析医学检索式并执行循证混合检索..."})
        try:
            search_res = await self._retrieval.search(
                query=resolved_query,
                top_k=top_k,
                filters=filters,
                live_backfill=live_backfill,
            )
        except Exception as exc:
            detail = f"{type(exc).__name__}: {exc}".strip(": ")
            yield format_sse("error", {"message": f"医学文献检索失败（{detail}）"})
            return

        plan_dict = search_res.plan.model_dump(mode="json")
        hits_dicts = [h.model_dump(mode="json") for h in search_res.hits]

        yield format_sse("plan", plan_dict)
        yield format_sse(
            "citations",
            {
                "hits": hits_dicts,
                "total_candidates": search_res.total_candidates,
                "live_backfill_count": search_res.live_backfill_count,
            },
        )

        # 6. Synthesize clinical answer with multi-turn context + long-term memory
        settings = self._retrieval.settings
        full_text_parts: list[str] = []
        synthesis_mode = "evidence_extractive"

        if settings.has_llm and search_res.hits:
            synthesis_mode = "llm"
            yield format_sse(
                "status",
                {"stage": "generating", "message": f"正在结合上下文与 {len(search_res.hits)} 篇循证文献生成临床综述..."},
            )
            try:
                history_window = self._context.compact_history(prior_messages)
                async for chunk in self._stream_llm_synthesis(
                    query=query,
                    hits=search_res.hits,
                    history_window=history_window,
                    memories=memories,
                    tool_result=calc_result,
                ):
                    full_text_parts.append(chunk)
                    yield format_sse("delta", {"text": chunk})
            except Exception:
                synthesis_mode = "evidence_extractive"
                full_text_parts.clear()
                fallback_text = (
                    "> 提示：外部 LLM 接口暂时不可用，已自动切换为循证摘要直出模式。\n\n"
                    + _build_extractive_brief(query, search_res.hits, calc_result, was_rewritten, resolved_query)
                )
                for chunk in _chunk_text(fallback_text, size=48):
                    full_text_parts.append(chunk)
                    yield format_sse("delta", {"text": chunk})
                    await asyncio.sleep(0.01)
        else:
            yield format_sse("status", {"stage": "generating", "message": "正在整理循证医学证据摘要..."})
            brief = _build_extractive_brief(
                query=query,
                hits=search_res.hits,
                tool_result=calc_result,
                was_rewritten=was_rewritten,
                rewritten_query=resolved_query,
            )
            for chunk in _chunk_text(brief, size=48):
                full_text_parts.append(chunk)
                yield format_sse("delta", {"text": chunk})
                await asyncio.sleep(0.01)

        answer_text = "".join(full_text_parts)

        # 7. Stage 5: Mandatory PMID citation verification
        allowed_pmids = [h.article.pmid for h in search_res.hits]
        verification = self._retrieval.verify_citations(answer_text=answer_text, allowed_pmids=allowed_pmids)
        verification_dict = verification.model_dump(mode="json")

        saved_msg = self._workspace.add_message(
            conversation_id=conv_id,
            role="assistant",
            content=answer_text,
            plan=plan_dict,
            citations=hits_dicts,
            verification=verification_dict,
            synthesis_mode=synthesis_mode,
        )

        yield format_sse("verified", {**verification_dict, "synthesis_mode": synthesis_mode})
        yield format_sse("done", {"conversation_id": conv_id, "message_id": saved_msg.id})

    async def _stream_llm_synthesis(
        self,
        query: str,
        hits: list[RetrievedHit],
        history_window: list[dict[str, str]],
        memories: list[MemoryRecord],
        tool_result: dict[str, Any] | None = None,
    ) -> AsyncIterator[str]:
        settings = self._retrieval.settings
        url = f"{settings.llm_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        evidence_ctx = _build_evidence_context(hits)
        mem_block = self._context.format_memories_for_prompt(memories)
        tool_block = f"\n\n【临床工具计算结果】\n{tool_result['summary']}" if tool_result else ""

        system_content = CLINICAL_SYSTEM_PROMPT
        if mem_block:
            system_content = f"{system_content}\n\n{mem_block}"

        messages: list[dict[str, str]] = [{"role": "system", "content": system_content}]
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


def _chunk_text(text: str, size: int = 48) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)]
