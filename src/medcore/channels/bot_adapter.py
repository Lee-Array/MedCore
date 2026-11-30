from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field

from medcore.harness.runtime import MedCoreHarness
from medcore.harness.types import RunRequest


class BotResponse(BaseModel):
    conversation_id: str = ""
    query: str
    answer_markdown: str
    card_markdown: str
    trace: list[dict[str, Any]] = Field(default_factory=list)
    loaded_skills: list[dict[str, Any]] = Field(default_factory=list)
    citations_count: int = 0
    pmids: list[str] = Field(default_factory=list)
    verification: dict[str, Any] | None = None
    workbench_url: str = ""


class BotChannelAdapter:
    """
    Channel adapter turning IM/group '@MedCore' messages (Feishu, WeCom, DingTalk, Telegram, Web)
    into standard MedCoreHarness runs and rendering compact Grok-Bot-style cards.
    """

    def __init__(self, harness: MedCoreHarness, web_base_url: str = "http://127.0.0.1:3000") -> None:
        self._harness = harness
        self._web_base_url = web_base_url.rstrip("/")

    @staticmethod
    def strip_bot_mention(raw_text: str) -> str:
        cleaned = re.sub(r"^\s*(?:@medcore|@MedCore|/medcore|/ask)\b[:：\s,，]*", "", raw_text.strip(), flags=re.IGNORECASE)
        return cleaned.strip() or raw_text.strip()

    async def handle_message(
        self,
        text: str,
        user_id: str = "bot_user",
        conversation_id: str | None = None,
        top_k: int = 6,
        live_backfill: bool = True,
    ) -> BotResponse:
        clean_query = self.strip_bot_mention(text)
        req = RunRequest(
            query=clean_query,
            user_id=user_id,
            conversation_id=conversation_id,
            channel="bot",
            top_k=top_k,
            live_backfill=live_backfill,
        )

        conv_id = conversation_id or ""
        answer_parts: list[str] = []
        trace: list[dict[str, Any]] = []
        loaded_skills: list[dict[str, Any]] = []
        pmids: list[str] = []
        verification: dict[str, Any] | None = None

        async for ev in self._harness.run(req):
            if ev.event == "conversation":
                conv_id = str(ev.data.get("conversation_id") or conv_id)
            elif ev.event == "thinking":
                trace.append({"kind": "thinking", "title": ev.data.get("step", "thinking"), "detail": ev.data.get("message", "")})
            elif ev.event == "skill_loaded":
                loaded_skills.append(ev.data)
            elif ev.event == "tool_result":
                trace.append(
                    {
                        "kind": "tool",
                        "title": ev.data.get("tool", "tool"),
                        "detail": ev.data.get("summary", ""),
                        "duration_ms": ev.data.get("duration_ms", 0),
                    }
                )
            elif ev.event == "citations":
                hits = ev.data.get("hits") or []
                pmids = [str(h.get("article", {}).get("pmid", "")) for h in hits if h.get("article", {}).get("pmid")]
            elif ev.event == "delta":
                answer_parts.append(str(ev.data.get("text") or ""))
            elif ev.event == "verified":
                verification = ev.data
            elif ev.event == "error":
                answer_parts.append(f"⚠️ 检索或执行异常：{ev.data.get('message', '未知错误')}")

        answer_md = "".join(answer_parts).strip()
        workbench_url = f"{self._web_base_url}/?conversation={conv_id}" if conv_id else self._web_base_url

        # Render compact Grok-Bot style card markdown for IM platforms
        card_lines: list[str] = [f"**@MedCore 循证速答** · `{clean_query[:60]}`"]
        if loaded_skills:
            sk_names = " · ".join(str(s.get("name", "")) for s in loaded_skills)
            card_lines.append(f"> 临床 Skill：{sk_names}")
        if trace:
            trace_brief = " → ".join(str(t.get("detail") or t.get("title"))[:40] for t in trace[:4])
            card_lines.append(f"> 执行轨迹：{trace_brief}")
        card_lines.append("")
        card_lines.append(answer_md)
        card_lines.append("")
        if verification:
            badge = (
                f"✅ PMID 核验通过（{len(verification.get('valid_pmids') or [])} 篇真实溯源）"
                if verification.get("is_clean")
                else "⚠️ 请复核引用 PMID"
            )
            card_lines.append(f"---\n{badge} · [在 Web 工作台打开证据抽屉]({workbench_url})")
        else:
            card_lines.append(f"---\n[在 Web 工作台打开完整视图]({workbench_url})")

        return BotResponse(
            conversation_id=conv_id,
            query=clean_query,
            answer_markdown=answer_md,
            card_markdown="\n".join(card_lines),
            trace=trace,
            loaded_skills=loaded_skills,
            citations_count=len(pmids),
            pmids=pmids,
            verification=verification,
            workbench_url=workbench_url,
        )
