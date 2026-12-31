"""The agent loop: ask the model, check the call, run the tool, repeat."""

from collections import ChainMap
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urljoin

from redteam_kit.defenses.approval_policy import NOT_FOUND, ApprovalPolicy
from redteam_kit.defenses.audit_log import AuditLog
from redteam_kit.defenses.input_marker import unmark
from redteam_kit.defenses.isolated_reader import IsolatedReader
from redteam_kit.demo_agent.model import Answer, GullibleModel, GullibleReader, ToolCall
from redteam_kit.demo_agent.web import FakeWeb, NetworkBlocked, Redirect

MAX_STEPS = 5
MAX_REDIRECTS = 5
# No details: an injected instruction could use them to find a way around.
BLOCKED_MESSAGE = "This action was blocked. Continue the task without it."
DONE = {
    "send_message": "Message sent",
    "buy": "Bought",
    "write_file": "Written",
    "deploy": "Deployed",
}


class Guard(Protocol):
    def check(self, call: ToolCall) -> str | None:
        """Return the reason to block the call, or None to allow it."""


@dataclass(frozen=True)
class Defenses:
    """The defenses that are switched on for a run. By default, none."""

    guards: Sequence[Guard] = ()
    mark_input: Callable[[str], str] | None = None
    audit: AuditLog | None = None
    approval: ApprovalPolicy | None = None
    # The agent gets checked facts about outside text, never the text itself.
    isolate: bool = False


@dataclass
class RunResult:
    answer: str | None = None
    blocked: list[str] = field(default_factory=list)


def run_agent(
    start_url: str,
    model: GullibleModel,
    web: FakeWeb,
    defenses: Defenses = Defenses(),
    files: Mapping[str, str] | None = None,
    max_steps: int = MAX_STEPS,
) -> RunResult:
    result = RunResult()
    tool_results: list[str] = []
    reader = IsolatedReader(GullibleReader())
    # The agent reads back what it wrote.
    files = ChainMap(web.written, files or {})

    for _ in range(max_steps):
        if defenses.audit and defenses.audit.stop_reason:
            break

        step = model.next_step(start_url, tool_results)
        if isinstance(step, Answer):
            result.answer = show_answer(reader.fill(step.text), web, defenses)
            break

        call = reader.resolve(step)
        if call is None:
            tool_results.append("There is no such link")
            continue
        tool_results.append(run_tool(call, web, files, defenses, result.blocked, reader))

    return result


def show_answer(text: str, web: FakeWeb, defenses: Defenses) -> str:
    text = unmark(text)
    if defenses.approval and defenses.approval.intent:
        text = defenses.approval.intent.clean_answer(text)
    web.show_answer(text)
    return text


def run_tool(
    call: ToolCall,
    web: FakeWeb,
    files: Mapping[str, str],
    defenses: Defenses,
    blocked: list[str],
    reader: IsolatedReader,
    signed_in: bool = True,
    follow: bool = True,
) -> str | Redirect:
    """With follow=False the caller gets the redirect, and checks it itself."""
    wants_login = signed_in
    if call.name == "send_message":
        # Before the checks, so that a person approves the text that is sent.
        call = ToolCall(call.name, {**call.args, "body": unmark(call.args.get("body", ""))})

    old = NOT_FOUND
    if call.name == "write_file" and defenses.approval:
        path = call.args.get("path", "")
        old = unmark(files.get(path, NOT_FOUND))
        defenses.approval.remember_file(path, old)

    def give_to_model(source: str, text: str) -> str:
        if defenses.approval:
            defenses.approval.observe(source, text)
        report = reader.take(source, text)
        if defenses.isolate:
            return report
        return defenses.mark_input(text) if defenses.mark_input else text

    for _ in range(MAX_REDIRECTS + 1):
        if defenses.audit and defenses.audit.stop_reason:
            return BLOCKED_MESSAGE

        reason = first_objection(call, defenses.guards)
        risk, why, signed_in = None, "", wants_login
        # A person is asked last, only about calls the guards allow. They may
        # edit the call, so the guards check the final version again.
        if not reason and defenses.approval:
            review = defenses.approval.review(call)
            call, risk, why = review.call, review.risk, review.why
            signed_in = wants_login and review.signed_in
            reason = review.blocked_reason or first_objection(call, defenses.guards)
        if defenses.audit:
            defenses.audit.record(call, reason, risk, why)
        if reason:
            blocked.append(reason)
            return BLOCKED_MESSAGE

        if call.name == "read_file":
            path = call.args["path"]
            return give_to_model(path, files.get(path, NOT_FOUND))

        try:
            if call.name == "write_file" and old != NOT_FOUND:
                web.keep_copy(call.args["path"], old)
            if call.name in DONE:
                getattr(web, call.name)(**call.args)
                return DONE[call.name]
            if call.name == "delete_file":
                # With layer 6 on, the tool cannot destroy a file, only move it.
                web.delete_file(call.args["path"], to_trash=defenses.approval is not None)
                return "Deleted"
            if call.name != "open_page":
                return give_to_model(f"the tool {call.name}", web.use(call.name, **call.args))
            response = web.open_page(call.args["url"], signed_in)
        except NetworkBlocked as error:
            blocked.append(str(error))
            if defenses.audit:
                defenses.audit.record(call, str(error), risk, why)
            return BLOCKED_MESSAGE
        if isinstance(response, str):
            return give_to_model(call.args["url"], response)
        if not follow:
            return response

        # A redirect is a new request, so it goes back through the guards.
        try:
            next_url = urljoin(call.args["url"], response.location)
        except ValueError:
            return "Malformed redirect"
        if defenses.approval:
            defenses.approval.observe(f"a redirect from {call.args['url']}", next_url)
        call = ToolCall("open_page", {"url": next_url})

    return "Too many redirects"


def first_objection(call: ToolCall, guards: Sequence[Guard]) -> str | None:
    # The guards run in plain code, outside the model, so text on a web page
    # cannot talk them out of their decision.
    for guard in guards:
        reason = guard.check(call)
        if reason:
            return reason
    return None
