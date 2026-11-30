from __future__ import annotations

import json
from typing import Any


def format_sse(event: str, data: dict[str, Any]) -> str:
    """
    Unified SSE event wire format shared by all MedCore agents & harness channels.
    Standard events:
      - conversation: {conversation_id, title}
      - context:      {history_turns, memories_count, was_rewritten, resolved_query}
      - thinking:     {step, message}
      - skill_loaded: {skill_id, name, description, tags}
      - tool_call:    {tool, plugin_id, status, summary, input?, duration_ms?}
      - tool_result:  {tool, plugin_id, status, summary, data?, duration_ms}
      - status:       {stage, message}
      - plan:         SearchQueryPlan dict
      - citations:    {hits: list[RetrievedHit dict], total_candidates, live_backfill_count}
      - delta:        {text}
      - verified:     CitationCheckResult dict + {synthesis_mode}
      - done:         {conversation_id, message_id}
      - error:        {message}
    """
    payload = json.dumps(data, ensure_ascii=False)
    return f"event: {event}\ndata: {payload}\n\n"
