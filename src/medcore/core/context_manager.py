from __future__ import annotations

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

    @staticmethod
    def format_memories_for_prompt(memories: list[MemoryRecord]) -> str:
        if not memories:
            return ""
        lines = [f"- [{m.category}] {m.content}" for m in memories[:8]]
        return "【当前医生长期记忆与偏好】\n" + "\n".join(lines)
