from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field

from medcore.harness.registry import PluginRegistry
from medcore.harness.types import PluginInfo, ToolResult, ToolSpec


class MCPServerConfig(BaseModel):
    name: str
    transport: str = "http"  # http | stdio
    url: str = ""
    command: str = ""
    args: list[str] = Field(default_factory=list)
    headers: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True
    source: str = "project"
    status: str = "configured"  # configured | connected | error | disabled
    tool_count: int = 0
    error: str = ""


class MCPBridge:
    """
    Loads standard mcp.json files (<repo>/mcp.json and ~/.medcore/mcp.json)
    and dynamically registers HTTP/JSON-RPC MCP Server tools into MedCore's PluginRegistry.
    """

    def __init__(self, search_paths: list[tuple[Path, str]] | None = None) -> None:
        self._search_paths = search_paths or []
        self._servers: dict[str, MCPServerConfig] = {}
        self.load_configs()

    def load_configs(self) -> list[MCPServerConfig]:
        loaded: dict[str, MCPServerConfig] = {}
        for path, source in self._search_paths:
            if not path.exists() or not path.is_file():
                continue
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            servers_map = raw.get("mcpServers") or raw.get("servers") or {}
            if not isinstance(servers_map, dict):
                continue
            for name, cfg in servers_map.items():
                if not isinstance(cfg, dict):
                    continue
                url = str(cfg.get("url") or "").strip()
                cmd = str(cfg.get("command") or "").strip()
                transport = "http" if url else ("stdio" if cmd else "unknown")
                loaded[name] = MCPServerConfig(
                    name=name,
                    transport=transport,
                    url=url,
                    command=cmd,
                    args=[str(a) for a in (cfg.get("args") or [])],
                    headers={str(k): str(v) for k, v in (cfg.get("headers") or {}).items()},
                    enabled=bool(cfg.get("enabled", True)),
                    source=source,
                    status="disabled" if not cfg.get("enabled", True) else "configured",
                )
        self._servers = loaded
        return list(self._servers.values())

    def list_servers(self) -> list[MCPServerConfig]:
        return list(self._servers.values())

    async def sync_into_registry(self, registry: PluginRegistry) -> list[MCPServerConfig]:
        """Discover tools from enabled HTTP MCP servers via JSON-RPC and register them as plugins."""
        for srv in self._servers.values():
            if not srv.enabled:
                srv.status = "disabled"
                continue
            if srv.transport != "http" or not srv.url:
                srv.status = "configured"
                continue

            try:
                tools = await self._fetch_http_tools(srv)
                plugin_id = f"mcp_{srv.name}"
                tool_specs: list[ToolSpec] = []
                handlers: dict[str, Any] = {}

                for t in tools:
                    raw_name = str(t.get("name") or "").strip()
                    if not raw_name:
                        continue
                    qualified_name = f"mcp.{srv.name}.{raw_name}"
                    tool_specs.append(
                        ToolSpec(
                            name=qualified_name,
                            plugin_id=plugin_id,
                            title=raw_name,
                            description=str(t.get("description") or f"MCP tool {raw_name} from {srv.name}"),
                            parameters=dict(t.get("inputSchema") or {"type": "object", "properties": {}}),
                        )
                    )
                    handlers[qualified_name] = self._make_http_tool_handler(srv, raw_name, qualified_name)

                registry.register_plugin(
                    PluginInfo(
                        id=plugin_id,
                        name=f"MCP: {srv.name}",
                        version="1.0.0",
                        description=f"通过 MCP 协议动态挂载的外部服务 ({srv.url})",
                        category="mcp",
                        source="mcp",
                        enabled=True,
                        tools=tool_specs,
                    ),
                    handlers=handlers,
                )
                srv.tool_count = len(tool_specs)
                srv.status = "connected"
                srv.error = ""
            except Exception as exc:
                srv.status = "error"
                srv.error = f"{type(exc).__name__}: {exc}"

        return list(self._servers.values())

    @staticmethod
    async def _fetch_http_tools(srv: MCPServerConfig) -> list[dict[str, Any]]:
        headers = {"Content-Type": "application/json", **srv.headers}
        payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(srv.url, headers=headers, json=payload)
            resp.raise_for_status()
            body = resp.json()
        result = body.get("result") or {}
        tools = result.get("tools") or []
        return tools if isinstance(tools, list) else []

    @staticmethod
    def _make_http_tool_handler(srv: MCPServerConfig, raw_name: str, qualified_name: str):
        async def _handler(args: dict[str, Any], _ctx: dict[str, Any]) -> ToolResult:
            headers = {"Content-Type": "application/json", **srv.headers}
            payload = {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": raw_name, "arguments": args},
            }
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(srv.url, headers=headers, json=payload)
                resp.raise_for_status()
                body = resp.json()
            result = body.get("result") or {}
            content_blocks = result.get("content") or []
            text_parts = [
                str(b.get("text", "")) for b in content_blocks if isinstance(b, dict) and b.get("text")
            ]
            summary = (" ".join(text_parts))[:300] or f"MCP 工具 {raw_name} 调用完成"
            return ToolResult(
                tool=qualified_name,
                plugin_id=f"mcp_{srv.name}",
                status="ok",
                summary=summary,
                input=args,
                data={"result": result},
            )

        return _handler


def build_default_mcp_bridge(project_root: Path | None = None) -> MCPBridge:
    root = project_root or Path(__file__).resolve().parents[3]
    return MCPBridge(
        search_paths=[
            (root / "mcp.json", "project"),
            (Path.home() / ".medcore" / "mcp.json", "local"),
        ]
    )
