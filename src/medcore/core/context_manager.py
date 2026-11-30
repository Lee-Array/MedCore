from __future__ import annotations

import json
import re

import httpx

from medcore.config import Settings
from medcore.db.workspace_store import ChatMessageRecord, MemoryRecord

# Signals that a user utterance is a follow-up referring back to previous turns
FOLLOWUP_PREFIXES = (
    "那",
    "如果",
    "但是",
    "还有",
    "另外",
    "它",
    "这个",
    "这种",
    "上述",
    "剂量",
    "禁忌",
    "不良反应",
    "副作用",
    "指南呢",
    "最新",
    "what about",
    "how about",
    "and ",
    "dose",
    "dosage",
    "contraindication",
)

# Patterns that express durable clinician preferences / profile facts
MEMORY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?:我是|我在|我平时主要看|我主攻)([^，。！？\n]{2,30})"), "specialty"),
    (re.compile(r"(?:我关注|我研究|我主要研究)([^，。！？\n]{2,30})"), "clinical_focus"),
    (re.compile(r"(?:以后请|请优先|我偏好|记住我)([^，。！？\n]{2,40})"), "preference"),
]


class ContextManager:
    """
    Manages short-term multi-turn conversation context, follow-up query rewriting,
    and per-user long-term memory extraction & injection.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @staticmethod
    def compact_history(
        messages: list[ChatMessageRecord],
        max_turns: int = 6,
        max_chars_per_msg: int = 600,
    ) -> list[dict[str, str]]:
        """Build a bounded sliding-window chat history for LLM multi-turn context."""
        recent = messages[-(max_turns * 2) :]
        window: list[dict[str, str]] = []
        for m in recent:
            text = m.content.strip()
            if len(text) > max_chars_per_msg:
                text = text[:max_chars_per_msg] + "…(已压缩)"
            window.append({"role": m.role, "content": text})
        return window

    async def compact_history_with_summary(
        self,
        messages: list[ChatMessageRecord],
        recent_turns: int = 4,
        max_chars_per_msg: int = 600,
    ) -> tuple[list[dict[str, str]], bool]:
        """
        Phase 2 Context Compaction:
        When conversation exceeds `recent_turns`, summarize older turns into a single
        structured clinical checkpoint while keeping recent turns intact.
        Returns (messages_window, did_compact).
        """
        keep_count = recent_turns * 2
        if len(messages) <= keep_count:
            return self.compact_history(messages, max_turns=recent_turns, max_chars_per_msg=max_chars_per_msg), False

        older = messages[:-keep_count]
        recent = messages[-keep_count:]

        older_user_topics = [m.content.strip()[:120] for m in older if m.role == "user"]
        fallback_summary = "前序临床讨论要点：" + "；".join(older_user_topics[-5:])
        summary_text = fallback_summary

        if self._settings.has_llm and older:
            try:
                transcript = "\n".join(
                    f"{'医生' if m.role == 'user' else '助手'}: {m.content.strip()[:260]}"
                    for m in older[-8:]
                )
                url = f"{self._settings.llm_base_url.rstrip('/')}/chat/completions"
                headers = {
                    "Authorization": f"Bearer {self._settings.llm_api_key}",
                    "Content-Type": "application/json",
                }
                prompt = (
                    "请把以下早期医学对话压缩为 120 字以内的结构化临床背景摘要"
                    "（保留患者特征、已讨论疾病/药物、关键约束，去掉寒暄与冗长细节）：\n\n"
                    f"{transcript}"
                )
                async with httpx.AsyncClient(timeout=12.0) as client:
                    resp = await client.post(
                        url,
                        headers=headers,
                        json={
                            "model": self._settings.llm_model,
                            "temperature": 0.0,
                            "messages": [{"role": "user", "content": prompt}],
                        },
                    )
                    resp.raise_for_status()
                    llm_sum = str(resp.json()["choices"][0]["message"]["content"]).strip()
                    if llm_sum:
                        summary_text = llm_sum[:320]
            except Exception:
                summary_text = fallback_summary

        window: list[dict[str, str]] = [
            {"role": "assistant", "content": f"【早期对话临床摘要（已自动压缩）】\n{summary_text}"}
        ]
        window.extend(self.compact_history(recent, max_turns=recent_turns, max_chars_per_msg=max_chars_per_msg))
        return window, True

    async def resolve_standalone_query(
        self,
        query: str,
        history: list[ChatMessageRecord],
        memories: list[MemoryRecord],
    ) -> tuple[str, bool]:
        """
        Resolve follow-up references (e.g. '那合并肾衰怎么调整剂量？') into a standalone
        clinical search query using prior turns. Returns (resolved_query, was_rewritten).
        """
        if not history:
            return query, False

        prev_user_msgs = [m.content for m in history if m.role == "user"]
        if not prev_user_msgs:
            return query, False

        q_clean = query.strip()
        q_lower = q_clean.lower()
        looks_like_followup = len(q_clean) <= 22 or any(q_lower.startswith(p) for p in FOLLOWUP_PREFIXES)

        if not looks_like_followup:
            return query, False

        last_topic = prev_user_msgs[-1].strip()

        if self._settings.has_llm:
            try:
                rewritten = await self._rewrite_with_llm(q_clean, prev_user_msgs[-3:], memories)
                if rewritten and rewritten.lower() != q_lower:
                    return rewritten, True
            except Exception:
                pass

        # Deterministic fallback: combine anchor topic from last user turn with follow-up refinement
        combined = f"{last_topic} {q_clean}"
        return combined, True

    async def _rewrite_with_llm(
        self,
        query: str,
        recent_user_queries: list[str],
        memories: list[MemoryRecord],
    ) -> str:
        url = f"{self._settings.llm_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        mem_hint = "; ".join(m.content for m in memories[:4])
        prompt = (
            "根据之前的医生提问，把当前追问改写为一句独立完整的临床文献检索问题（只输出改写后的一句话，不要解释）。\n"
            f"医生背景记忆：{mem_hint or '无'}\n"
            f"历史提问：{' -> '.join(recent_user_queries)}\n"
            f"当前追问：{query}"
        )
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                url,
                headers=headers,
                json={
                    "model": self._settings.llm_model,
                    "temperature": 0.0,
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
            resp.raise_for_status()
            return str(resp.json()["choices"][0]["message"]["content"]).strip()

    @staticmethod
    def extract_memory_candidates(query: str) -> list[tuple[str, str]]:
        """Extract explicit clinician profile / preference statements to store in long-term memory."""
        found: list[tuple[str, str]] = []
        for pattern, category in MEMORY_PATTERNS:
            for match in pattern.finditer(query):
                snippet = match.group(0).strip()
                if len(snippet) >= 4:
                    found.append((category, snippet))
        return found

    async def extract_memories_with_llm(
        self,
        query: str,
        existing_memories: list[MemoryRecord],
    ) -> list[tuple[str, str, bool]]:
        """
        Phase 2 Long-Term Memory Extractor:
        Returns list of (category, content, supersede_same_category).
        Only triggers LLM when query contains self-referential signals to avoid extra latency.
        """
        if not self._settings.has_llm:
            return []
        if not any(tok in query for tok in ("我", "平时", "习惯", "偏好", "科室", "以后", "记住", "主攻")):
            return []

        existing_text = "; ".join(f"[{m.category}] {m.content}" for m in existing_memories[:8]) or "无"
        url = f"{self._settings.llm_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        prompt = (
            "判断医生这句话是否包含值得长期记住的个人稳定信息（如所属科室 specialty、长期研究方向 clinical_focus、回答偏好 preference）。\n"
            "仅返回 JSON：{\"items\": [{\"category\": \"specialty|clinical_focus|preference\", \"content\": \"精简中文陈述\", \"supersede\": false}]}\n"
            "如果没有值得长期记忆的信息（仅是一次性临床提问），返回 {\"items\": []}。\n"
            "如果新信息推翻了已有同类信息（例如更换了科室或偏好），将 supersede 设为 true。\n"
            f"已有记忆：{existing_text}\n"
            f"医生当前发言：{query}"
        )
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    url,
                    headers=headers,
                    json={
                        "model": self._settings.llm_model,
                        "temperature": 0.0,
                        "response_format": {"type": "json_object"},
                        "messages": [{"role": "user", "content": prompt}],
                    },
                )
                resp.raise_for_status()
                raw = json.loads(resp.json()["choices"][0]["message"]["content"])
            out: list[tuple[str, str, bool]] = []
            for item in raw.get("items") or []:
                cat = str(item.get("category") or "preference").strip()
                content = str(item.get("content") or "").strip()
                supersede = bool(item.get("supersede", False))
                if len(content) >= 4:
                    out.append((cat, content, supersede))
            return out
        except Exception:
            return []

    @staticmethod
    def format_memories_for_prompt(memories: list[MemoryRecord]) -> str:
        if not memories:
            return ""
        lines = [
            f"- [{'科室共享' if m.scope == 'team' else '个人'}/{m.category}] {m.content}"
            for m in memories[:10]
        ]
        return "【当前医生长期记忆与偏好】\n" + "\n".join(lines)
