"""Record observed agent and tool events for the person reviewing them.

This is an operational log of what the SDK reports, not the model's private
reasoning. Each application decides which tool arguments to preview and how
much output to keep.
"""
import json
from contextvars import ContextVar
from datetime import datetime, timezone

from agents import RunHooks


activity_sink = ContextVar("activity_sink", default=None)
INPUT_LIMIT = OUTPUT_LIMIT = 12000
# What the Agents SDK returns to the model when a tool raises an exception.
SDK_TOOL_ERROR = "An error occurred while running the tool."


class Activity(RunHooks):
    def __init__(self, *, preview_args=None, output_limits=None):
        """preview_args maps a tool name to argument names shown as a short summary.
        output_limits raises the stored output size for tools whose result the page reads back."""
        self.events = []
        self.pending = {}
        self.preview_args = preview_args or {}
        self.output_limits = output_limits or {}

    def add(self, agent, action, status, detail=None):
        event = {"agent": agent, "action": action, "status": status,
                 "time": datetime.now(timezone.utc).isoformat()}
        if detail:
            event["detail"] = detail
        self.events.append(event)
        return event

    def emit(self):
        sink = activity_sink.get()
        if sink is not None:
            sink([dict(event) for event in self.events])

    async def on_agent_start(self, context, agent):
        self.add(agent.name, "Agent started", "completed")
        self.emit()

    async def on_tool_start(self, context, agent, tool):
        call_id = getattr(context, "tool_call_id", None)
        args = getattr(context, "tool_arguments", None)
        detail = None
        # Only show low-risk, useful arguments chosen by the application.
        if args and tool.name in self.preview_args:
            try:
                parsed = json.loads(args)
                detail = next((str(parsed[k])[:120] for k in self.preview_args[tool.name] if k in parsed), None)
            except (TypeError, ValueError):
                pass
        event = self.add(agent.name, tool.name, "started", detail)
        if args:
            # No credentials are passed to tools. Bound payloads to keep history small.
            event["input"] = str(args)[:INPUT_LIMIT]
        if call_id:
            self.pending[call_id] = event
        self.emit()

    async def on_tool_end(self, context, agent, tool, result):
        event = self.pending.pop(getattr(context, "tool_call_id", None), None)
        if event is None:
            return
        # Some tools return an error object rather than raising an exception.
        data = result
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except (ValueError, TypeError):
                data = None
        limit = self.output_limits.get(tool.name, OUTPUT_LIMIT)
        event["output"] = (json.dumps(result, default=str) if isinstance(result, (dict, list)) else str(result))[:limit]
        failed = (isinstance(data, dict) and data.get("error")) or result == SDK_TOOL_ERROR
        event["status"] = "failed" if failed else "returned"
        if failed:
            event["detail"] = str(data["error"] if isinstance(data, dict) else result)[:200]
        self.emit()

    async def on_llm_end(self, context, agent, response):
        # Hosted web search happens at the provider, outside local tool hooks.
        for item in response.output:
            if getattr(item, "type", None) == "web_search_call":
                status = getattr(item, "status", None)
                self.add(agent.name, "web_search",
                         "completed" if status == "completed" else "failed" if status == "failed" else "reported",
                         "Provider reported status: " + str(status or "unknown"))
                self.emit()
