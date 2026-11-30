from __future__ import annotations

import inspect
import re
import time
from pathlib import Path
from typing import Any

from medcore.harness.types import PluginInfo, SkillInfo, ToolHandler, ToolResult, ToolSpec


class PluginRegistry:
    """
    Central registry for MedCore plugins and callable tools.
    Supports runtime enable/disable toggles, OpenAI function-calling schema export,
    and safe timed tool invocation.
    """

    def __init__(self) -> None:
        self._plugins: dict[str, PluginInfo] = {}
        self._tools: dict[str, ToolSpec] = {}
        self._handlers: dict[str, ToolHandler] = {}

    def register_plugin(
        self,
        plugin: PluginInfo,
        handlers: dict[str, ToolHandler] | None = None,
    ) -> None:
        self._plugins[plugin.id] = plugin
        handlers = handlers or {}
        for spec in plugin.tools:
            spec.plugin_id = plugin.id
            self._tools[spec.name] = spec
            if spec.name in handlers:
                self._handlers[spec.name] = handlers[spec.name]

    def register_tool(self, spec: ToolSpec, handler: ToolHandler) -> None:
        if spec.plugin_id not in self._plugins:
            self._plugins[spec.plugin_id] = PluginInfo(
                id=spec.plugin_id,
                name=spec.plugin_id,
                tools=[spec],
            )
        else:
            existing = self._plugins[spec.plugin_id].tools
            if all(t.name != spec.name for t in existing):
                existing.append(spec)
        self._tools[spec.name] = spec
        self._handlers[spec.name] = handler

    def list_plugins(self) -> list[PluginInfo]:
        return list(self._plugins.values())

    def get_plugin(self, plugin_id: str) -> PluginInfo | None:
        return self._plugins.get(plugin_id)

    def set_plugin_enabled(self, plugin_id: str, enabled: bool) -> PluginInfo | None:
        plugin = self._plugins.get(plugin_id)
        if plugin is None:
            return None
        plugin.enabled = enabled
        for t in plugin.tools:
            t.enabled = enabled
        return plugin

    def is_plugin_enabled(self, plugin_id: str, allowed_plugins: list[str] | None = None) -> bool:
        plugin = self._plugins.get(plugin_id)
        if plugin is None or not plugin.enabled:
            return False
        if allowed_plugins is not None:
            return plugin_id in allowed_plugins
        return True

    def list_active_tools(self, allowed_plugins: list[str] | None = None) -> list[ToolSpec]:
        active: list[ToolSpec] = []
        for plugin in self._plugins.values():
            if not self.is_plugin_enabled(plugin.id, allowed_plugins):
                continue
            for spec in plugin.tools:
                if spec.enabled:
                    active.append(spec)
        return active

    def export_openai_tools(self, allowed_plugins: list[str] | None = None) -> list[dict[str, Any]]:
        return [t.to_openai_tool() for t in self.list_active_tools(allowed_plugins)]

    async def invoke(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
    ) -> ToolResult:
        spec = self._tools.get(tool_name)
        handler = self._handlers.get(tool_name)
        args = arguments or {}
        ctx = context or {}
        if spec is None or handler is None:
            return ToolResult(
                tool=tool_name,
                status="error",
                summary=f"未找到工具：{tool_name}",
                input=args,
            )

        t0 = time.perf_counter()
        try:
            raw = handler(args, ctx)
            result = await raw if inspect.isawaitable(raw) else raw
            result.duration_ms = int((time.perf_counter() - t0) * 1000)
            result.plugin_id = spec.plugin_id
            return result
        except Exception as exc:
            return ToolResult(
                tool=tool_name,
                plugin_id=spec.plugin_id,
                status="error",
                summary=f"工具执行失败：{type(exc).__name__}: {exc}",
                input=args,
                duration_ms=int((time.perf_counter() - t0) * 1000),
            )


def _parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Lightweight YAML frontmatter parser (no extra PyYAML dependency required)."""
    stripped = text.lstrip("\ufeff")
    if not stripped.startswith("---"):
        return {}, stripped.strip()

    match = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", stripped, flags=re.DOTALL)
    if not match:
        return {}, stripped.strip()

    raw_meta, body = match.group(1), match.group(2).strip()
    meta: dict[str, Any] = {}
    current_list_key: str | None = None

    for raw_line in raw_meta.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("- ") and current_list_key:
            meta.setdefault(current_list_key, []).append(line[2:].strip().strip('"').strip("'"))
            continue
        if ":" in line:
            key, val = line.split(":", 1)
            key = key.strip()
            val = val.strip()
            if not val:
                meta[key] = []
                current_list_key = key
            elif val.startswith("[") and val.endswith("]"):
                items = [x.strip().strip('"').strip("'") for x in val[1:-1].split(",") if x.strip()]
                meta[key] = items
                current_list_key = None
            else:
                meta[key] = val.strip('"').strip("'")
                current_list_key = None
    return meta, body


class SkillLoader:
    """
    Loads Markdown clinical Skills (SKILL.md / *.md) from built-in project directories
    and user-local directories (e.g. ~/.medcore/skills) with trigger-based matching.
    """

    def __init__(self, search_dirs: list[tuple[Path, str]] | None = None) -> None:
        self._search_dirs = search_dirs or []
        self._skills: dict[str, SkillInfo] = {}
        self.reload()

    def reload(self) -> list[SkillInfo]:
        previous_enabled = {sid: s.enabled for sid, s in self._skills.items()}
        loaded: dict[str, SkillInfo] = {}

        for directory, source in self._search_dirs:
            if not directory.exists() or not directory.is_dir():
                continue
            candidates = sorted(directory.glob("*.md")) + sorted(directory.glob("*/SKILL.md"))
            for path in candidates:
                skill = self._load_file(path, source=source)
                if skill is None:
                    continue
                if skill.id in previous_enabled:
                    skill.enabled = previous_enabled[skill.id]
                loaded[skill.id] = skill

        self._skills = loaded
        return list(self._skills.values())

    @staticmethod
    def _load_file(path: Path, source: str) -> SkillInfo | None:
        try:
            content = path.read_text(encoding="utf-8")
        except OSError:
            return None
        meta, body = _parse_frontmatter(content)
        default_id = path.parent.name if path.name.upper() == "SKILL.MD" else path.stem
        skill_id = str(meta.get("id") or default_id).strip()
        name = str(meta.get("name") or skill_id).strip()
        description = str(meta.get("description") or "").strip()
        raw_triggers = meta.get("triggers") or []
        triggers = [str(t).strip() for t in raw_triggers if str(t).strip()] if isinstance(raw_triggers, list) else []
        raw_tags = meta.get("tags") or []
        tags = [str(t).strip() for t in raw_tags if str(t).strip()] if isinstance(raw_tags, list) else []

        return SkillInfo(
            id=skill_id,
            name=name,
            description=description,
            triggers=triggers,
            tags=tags,
            source="local" if source == "local" else "builtin",
            enabled=True,
            path=str(path),
            instructions=body,
        )

    def list_skills(self) -> list[SkillInfo]:
        return list(self._skills.values())

    def get_skill(self, skill_id: str) -> SkillInfo | None:
        return self._skills.get(skill_id)

    def set_skill_enabled(self, skill_id: str, enabled: bool) -> SkillInfo | None:
        skill = self._skills.get(skill_id)
        if skill is None:
            return None
        skill.enabled = enabled
        return skill

    def match_skills(
        self,
        query: str,
        allowed_skills: list[str] | None = None,
        max_skills: int = 2,
    ) -> list[SkillInfo]:
        """Match relevant clinical skills via explicit @skill mention or trigger keywords."""
        q_lower = query.lower()
        scored: list[tuple[int, SkillInfo]] = []

        for skill in self._skills.values():
            if not skill.enabled:
                continue
            if allowed_skills is not None and skill.id not in allowed_skills:
                continue

            score = 0
            if f"@{skill.id.lower()}" in q_lower or f"/{skill.id.lower()}" in q_lower:
                score += 100
            for kw in skill.triggers:
                if kw.lower() in q_lower:
                    score += 10
            if score > 0:
                scored.append((score, skill))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [s for _, s in scored[:max_skills]]
