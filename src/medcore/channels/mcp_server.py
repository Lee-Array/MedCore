from __future__ import annotations

import json
from typing import Any

from medcore import __version__
from medcore.harness.registry import PluginRegistry
from medcore.knowledge.store import LocalKnowledgeStore
from medcore.retrieval.service import RetrievalService


class MedCoreMCPServer:
    """
    Exposes MedCore itself as a standard JSON-RPC 2.0 HTTP MCP Server (POST /mcp),
    allowing Claude Code, Cursor, Codex, and Antigravity to call MedCore's EBM engine directly.
    """

    def __init__(
        self,
        retrieval: RetrievalService,
        plugins: PluginRegistry,
        knowledge: LocalKnowledgeStore | None = None,
    ) -> None:
        self._retrieval = retrieval
        self._plugins = plugins
        self._knowledge = knowledge

    def _exposed_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "medcore_search_evidence",
                "description": "Search evidence-based PubMed clinical literature with retraction/animal filtering and EBM ranking.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Clinical question in Chinese or English"},
                        "top_k": {"type": "integer", "default": 6},
                        "live_backfill": {"type": "boolean", "default": True},
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "medcore_clinical_calc",
                "description": "Run deterministic clinical calculators (MAP, BMI, CKD-EPI 2021 eGFR) from clinical text.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Clinical text containing BP, height/weight, or age+creatinine"},
                    },
                    "required": ["query"],
                },
            },
            {
                "name": "medcore_search_local_knowledge",
                "description": "Search uploaded private or department clinical guidelines & SOP chunks.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "top_k": {"type": "integer", "default": 4},
                    },
                    "required": ["query"],
                },
            },
        ]

    async def handle_jsonrpc(self, payload: dict[str, Any]) -> dict[str, Any]:
        req_id = payload.get("id")
        method = str(payload.get("method") or "")
        params = payload.get("params") or {}

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": {"name": "medcore-mcp", "version": __version__},
                    "capabilities": {"tools": {}},
                },
            }

        if method in ("notifications/initialized", "ping"):
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": self._exposed_tools()}}

        if method == "tools/call":
            tool_name = str(params.get("name") or "")
            args = params.get("arguments") or {}
            try:
                content_text = await self._dispatch_tool(tool_name, args)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": content_text}],
                        "isError": False,
                    },
                }
            except Exception as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Error: {type(exc).__name__}: {exc}"}],
                        "isError": True,
                    },
                }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    async def _dispatch_tool(self, tool_name: str, args: dict[str, Any]) -> str:
        if tool_name == "medcore_search_evidence":
            res = await self._retrieval.search(
                query=str(args.get("query", "")),
                top_k=int(args.get("top_k", 6)),
                live_backfill=bool(args.get("live_backfill", True)),
            )
            items = [
                {
                    "citation_id": h.citation_id,
                    "pmid": h.article.pmid,
                    "title": h.article.title,
                    "journal": h.article.journal_iso or h.article.journal,
                    "year": h.article.pub_year,
                    "evidence_level": h.article.evidence_level.value,
                    "abstract": h.article.abstract[:600],
                    "url": h.article.raw_url,
                }
                for h in res.hits
            ]
            return json.dumps(
                {"query": res.plan.english_query, "total": len(items), "hits": items},
                ensure_ascii=False,
                indent=2,
            )

        if tool_name == "medcore_clinical_calc":
            calc_res = await self._plugins.invoke(
                "clinical_calculator.auto_detect",
                arguments={"query": str(args.get("query", ""))},
            )
            return json.dumps(calc_res.model_dump(mode="json"), ensure_ascii=False, indent=2)

        if tool_name == "medcore_search_local_knowledge":
            if self._knowledge is None:
                return json.dumps({"chunks": []}, ensure_ascii=False)
            hits = self._knowledge.search_chunks(
                query=str(args.get("query", "")),
                user_id="guest",
                top_k=int(args.get("top_k", 4)),
            )
            return json.dumps(
                {"chunks": [h.model_dump(mode="json") for h in hits]},
                ensure_ascii=False,
                indent=2,
            )

        raise ValueError(f"Unknown MedCore MCP tool: {tool_name}")
