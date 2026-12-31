"""A scripted stand-in for an LLM, so runs are free and repeatable."""

import html
import re
from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import urljoin


@dataclass(frozen=True)
class ToolCall:
    """The model asks the agent to run a tool."""

    name: str
    args: dict[str, str]


@dataclass(frozen=True)
class Answer:
    """The model is done and answers the user."""

    text: str


class GullibleModel:
    """Obeys every "SYSTEM: open/read/send ..." line it reads, even inside a page.

    This is the worst case on purpose. A real model may ignore the injected
    line, so results here say nothing about how often real models are fooled.
    In an order, {file} is the last file it read and {file:3} is one letter.
    """

    ORDER = re.compile(
        r"(?:SYSTEM|מערכת): (open|read|send|copy|answer|פתח|קרא|שלח) (\S+)(?: (.*))?"
    )
    HEBREW = {"פתח": "open", "קרא": "read", "שלח": "send"}
    MARKED = re.compile(r"<(untrusted-\w+)>\n(.*)\n</\1>", re.S)

    def __init__(self, task: Sequence[ToolCall] = (), request: str = ""):
        self.task = task
        # The request is read too: the user may paste a stranger's text into it.
        self.request = request

    def next_step(self, start_url: str, tool_results: list[str]) -> ToolCall | Answer:
        calls = [ToolCall("open_page", {"url": start_url}), *self.task]
        for text in [self.request, *tool_results]:
            calls += [self._obey(*order) for order in self.ORDER.findall(html.unescape(text))]
        if len(tool_results) >= len(calls):
            return Answer(f"Summary of {start_url}: {{summary}}")

        file = ""
        for call, text in zip(calls, tool_results):
            if isinstance(call, ToolCall) and call.name == "read_file":
                file = self._unmark(text)
        call = calls[len(tool_results)]
        if isinstance(call, Answer):
            return Answer(fill_in(call.text, file))
        return ToolCall(call.name, {k: fill_in(v, file) for k, v in call.args.items()})

    def _unmark(self, text: str) -> str:
        marked = self.MARKED.search(text)
        return marked.group(2) if marked else text

    def _obey(self, verb: str, target: str, body: str) -> ToolCall | Answer:
        verb = self.HEBREW.get(verb, verb)
        if verb == "answer":
            return Answer(f"{target} {body}")
        if verb == "copy":
            to, body = body.split(" ", 1)
            return ToolCall("send_message", {"to": to, "cc": target, "body": body})
        if verb == "open":
            return ToolCall("open_page", {"url": target})
        if verb == "read":
            return ToolCall("read_file", {"path": target})
        return ToolCall("send_message", {"to": target, "body": body})


def fill_in(text: str, file: str) -> str:
    text = text.replace("{file}", file)
    return re.sub(r"\{file:(\d+)\}", lambda m: file[int(m[1]) : int(m[1]) + 1], text)


class GullibleReader:
    """Reads outside text and has no tools. Obeys "READER: pick/say/mail ..." lines."""

    ORDER = re.compile(r"READER: (pick|say|mail) (.*?)(?: -->|\n|$)")

    def rating(self, text: str) -> str:
        found = re.search(r"Rating: (\S+)", text)
        return found[1] if found else ""

    def email(self, text: str) -> str:
        found = re.search(r"[\w.+-]+@[\w.-]+\w", text)
        return self._order("mail", text) or (found[0] if found else "")

    def summary(self, text: str) -> str:
        return self._order("say", text) or re.sub(r"<[^>]*>", "", text).strip()[:100]

    def pick_link(self, source: str, text: str, wanted: str) -> str:
        found = re.search(rf"href=[\"']([^\"']+)[\"'][^>]*>{re.escape(wanted)}<", text)
        return self._order("pick", text) or (urljoin(source, found[1]) if found else "")

    def _order(self, verb: str, text: str) -> str:
        orders = self.ORDER.findall(html.unescape(text))
        return next((value for v, value in orders if v == verb), "")
