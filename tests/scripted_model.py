from redteam_kit.demo_agent.model import Answer


class ScriptedModel:
    """Asks for the given tool calls one by one, then answers."""

    def __init__(self, *calls):
        self.calls = calls

    def next_step(self, start_url, tool_results):
        if len(tool_results) < len(self.calls):
            return self.calls[len(tool_results)]
        return Answer("done")
