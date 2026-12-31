"""Layer 3: give the agent only the tools this task needs."""

from redteam_kit.demo_agent.model import ToolCall


class PermissionGuard:
    def __init__(self, granted_tools: set[str]):
        self.granted_tools = granted_tools

    def check(self, call: ToolCall) -> str | None:
        if call.name not in self.granted_tools:
            return f"tool {call.name!r} is not granted for this task"
        return None
