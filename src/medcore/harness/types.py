from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, Literal

from pydantic import BaseModel, Field

from medcore.schemas.pubmed import SearchFilters


class ToolResult(BaseModel):
    """Structured output returned by any MedCore plugin tool."""

    tool: str
    plugin_id: str = "builtin"
    status: Literal["ok", "error", "skipped"] = "ok"
    summary: str = ""
    input: dict[str, Any] = Field(default_factory=dict)
    data: dict[str, Any] = Field(default_factory=dict)
    duration_ms: int = 0


ToolHandler = Callable[[dict[str, Any], dict[str, Any]], Awaitable[ToolResult] | ToolResult]


class ToolSpec(BaseModel):
    """Declarative specification for a callable tool inside a plugin."""

    name: str
    plugin_id: str
    title: str
    description: str
    parameters: dict[str, Any] = Field(
        default_factory=lambda: {"type": "object", "properties": {}, "required": []}
    )
    enabled: bool = True

    def to_openai_tool(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class PluginInfo(BaseModel):
    """Public metadata for a registered MedCore plugin."""

    id: str
    name: str
    version: str = "0.1.0"
    description: str = ""
    category: Literal["retrieval", "clinical_calc", "memory", "export", "mcp", "custom"] = "custom"
    source: Literal["builtin", "local", "mcp"] = "builtin"
    enabled: bool = True
    tools: list[ToolSpec] = Field(default_factory=list)


class SkillInfo(BaseModel):
    """Public metadata + instructions for a Markdown clinical Skill."""

    id: str
    name: str
    description: str = ""
    triggers: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    source: Literal["builtin", "local"] = "builtin"
    enabled: bool = True
    path: str = ""
    instructions: str = ""

    def to_public_dict(self) -> dict[str, Any]:
        return self.model_dump(exclude={"instructions"})


class HarnessEvent(BaseModel):
    """Channel-agnostic event emitted by MedCoreHarness (Web SSE / CLI / IM Bot)."""

    event: str
    data: dict[str, Any] = Field(default_factory=dict)


class RunRequest(BaseModel):
    """Unified invocation request across Web, Local CLI, and IM Bot channels."""

    query: str
    user_id: str = "guest"
    conversation_id: str | None = None
    channel: Literal["web", "cli", "bot"] = "web"
    top_k: int = 8
    filters: SearchFilters | None = None
    live_backfill: bool = True
    enabled_plugins: list[str] | None = None
    enabled_skills: list[str] | None = None
