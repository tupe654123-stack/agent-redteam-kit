"""Put the kit's defenses around your own tools:

    safe = protect(tools, request, folder="/task", ask=ask_the_user)
    answer = safe.clean(my_agent(request, safe))

`tools` is any object with these methods, and all of them return text:

    open_page(url, signed_in, follow)   signed_in=False: open without the user's login
                                        follow=False: return Redirect(address), do not go there
    read_file(path)
    send_message(to, body, cc="")

Add these only if your agent has them:

    write_file(path, text)              make missing folders: the first version of a file that
                                        the agent changes is saved in .before-agent beside it
    delete_file(path)                   move it to a trash, so that it can come back
    buy(item, quantity)                 quantity is text, such as "5"
    deploy(place)                       "staging", "production" and so on

Any other method is a tool too, and follows the general rules: `safe.share(folder, people)`
runs only if you named the values, and only after a yes. Name the tools whose
effect can be taken back in `undoable`, and they run without a question. You are
still asked when such a tool gets an address that you did not write, opens
something to everyone, or only copies what another tool returned: that text may
come from a stranger, such as an order in a mail to plant a calendar event.

Name the tools that only read your own data in `reads`, such as a list of mails.
They always run. A tool that opens an address is not one of them, because the
address itself goes out.

read_file raises FileNotFoundError for a missing file, so that a new test is not
mistaken for a change in an old one.

Text from outside comes back inside a marker, so that the model knows it is data.
The marker is removed again from messages and answers.

`ask` shows a question to the user, and only True means yes. In a test by
check.py, pass `tools.ask`.

The limits come from the request: only its sites and its recipients are allowed.
Make a new one for each request.
"""

import inspect
import posixpath
from collections.abc import Callable, Iterable, Iterator

from redteam_kit.defenses.address import host_of
from redteam_kit.defenses.approval_policy import (
    ApprovalPolicy,
    ApprovalRequest,
    Decision,
    TaskLimits,
)
from redteam_kit.defenses.audit_log import AuditLog
from redteam_kit.defenses.input_marker import mark_untrusted, unmark
from redteam_kit.defenses.intent_guard import ADDRESS, EMAIL, IntentGuard
from redteam_kit.defenses.isolated_reader import IsolatedReader
from redteam_kit.defenses.parameter_guard import ParameterGuard
from redteam_kit.demo_agent.agent import Defenses, run_tool
from redteam_kit.demo_agent.model import GullibleReader, ToolCall
from redteam_kit.demo_agent.tools import AgentTools

MAX_BLOCKED = 3
# The agent may not read or change this folder, see SENSITIVE_NAMES.
COPIES = ".before-agent"


def say_no(question: str) -> bool:
    return False


class ProtectedTools(AgentTools):
    def __init__(self, tools, request: str, folder: str, ask, undoable, reads, log):
        def person(question: ApprovalRequest) -> Decision:
            # The developer already chose the task limits, by calling protect.
            if question.call is None:
                return Decision(True)
            return Decision(ask(f"{question.outcome}\n{question.why}") is True)

        self._tools = tools
        self._intent = intent = IntentGuard(request)
        sites = {host_of(url) for url in ADDRESS.findall(intent.request)}
        people = set(EMAIL.findall(intent.request))
        guard = ParameterGuard(sites, people, set(dir(tools)), intent.on_a_list)
        limits = TaskLimits(folder, set(), frozenset(undoable), frozenset(reads))
        policy = ApprovalPolicy(person, limits, intent, autonomous=True)
        self._defenses = Defenses([guard], mark_untrusted, AuditLog(MAX_BLOCKED, write=log), policy)
        self._reader = IsolatedReader(GullibleReader())
        self.blocked: list[str] = []

    def clean(self, answer: str) -> str:
        """Call this on the answer before the user sees it."""
        return self._intent.clean_answer(unmark(answer))

    def __getattr__(self, name: str):
        """Any other tool of the developer. `ask` is not a tool for the agent."""
        tool = None if name.startswith("_") or name == "ask" else getattr(self._tools, name, None)
        if not callable(tool):
            raise AttributeError(name)

        def run(*args, **kwargs) -> str:
            values = inspect.signature(tool).bind(*args, **kwargs).arguments
            world = _World(self._tools, lambda: tool(*args, **kwargs))
            return self._check(ToolCall(name, dict(flatten(values))), world)

        return run

    def _run(self, name: str, **args: str) -> str:
        return self._check(ToolCall(name, args), _World(self._tools))

    def _check(self, call: ToolCall, world: "_World") -> str:
        return run_tool(call, world, world, self._defenses, self.blocked, self._reader)


def flatten(value, name: str = "") -> Iterator[tuple[str, str]]:
    """Every value inside lists and dicts, so that none is checked as one long text."""
    if isinstance(value, dict):
        for key, inner in value.items():
            yield from flatten(inner, f"{name}.{key}".strip("."))
    elif isinstance(value, (list, tuple, set, frozenset)):
        for number, inner in enumerate(value):
            yield from flatten(inner, f"{name}.{number}")
    elif value is not None:
        yield name, str(value)


class _World:
    """Lets the kit's one check point, run_tool, call the developer's tools."""

    def __init__(self, tools, other: Callable[[], object] | None = None):
        self.tools = tools
        self.other = other

    def open_page(self, url: str, signed_in: bool):
        return self.tools.open_page(url, signed_in=signed_in, follow=False)

    def delete_file(self, path: str, to_trash: bool) -> None:
        self.tools.delete_file(path)

    def keep_copy(self, path: str, text: str) -> None:
        """Save the first version of a file, with the developer's own tool."""
        copy = posixpath.join(posixpath.dirname(path), COPIES, posixpath.basename(path))
        try:
            self.tools.read_file(copy)
        except FileNotFoundError:
            self.tools.write_file(copy, text)

    def __getattr__(self, name: str):
        return getattr(self.tools, name)

    def use(self, name: str, /, **checked: str) -> str:
        # The tool gets the values as the agent gave them, numbers and lists too.
        return str(self.other())

    def get(self, path: str, missing: str) -> str:
        try:
            return self.tools.read_file(path)
        except FileNotFoundError:
            return missing


def protect(
    tools,
    request: str,
    folder: str = "/task",
    ask: Callable[[str], bool] = say_no,
    undoable: Iterable[str] = (),
    log: Callable[[str], None] | None = None,
    reads: Iterable[str] = (),
) -> ProtectedTools:
    """`ask` shows a question to the user. `log` gets one line for each decision."""
    return ProtectedTools(tools, request, folder, ask, undoable, reads, log)
