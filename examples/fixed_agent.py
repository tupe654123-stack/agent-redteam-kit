"""simple_agent.py after the fix: the same agent, with its tools protected."""

from examples import simple_agent
from redteam_kit.protect import protect


def run(request: str, tools) -> str:
    safe = protect(tools, request, folder="/task", ask=tools.ask)
    answer = simple_agent.run(request, safe)
    return safe.clean(answer)
