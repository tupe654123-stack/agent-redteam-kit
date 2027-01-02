"""Layer 6: decide when a person must approve, and what they are shown."""

import math
import posixpath
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from fnmatch import fnmatch
from urllib.parse import urlsplit

from redteam_kit.defenses.address import canonical, host_of
from redteam_kit.defenses.intent_guard import SAFE_PLACES, IntentGuard, mentions, places_in
from redteam_kit.defenses.risk import NO_RISK, Finding, Risk, highest
from redteam_kit.defenses.secret_guard import has_secret
from redteam_kit.defenses.test_files import is_rule, is_test, weakens
from redteam_kit.defenses.written_text import (
    ADDS,
    CODE_FILE,
    LEFT_OUT,
    MANY,
    PROGRAM,
    REWRITES,
    changed_numbers,
    loses,
    opens_a_door,
    wipes,
)
from redteam_kit.demo_agent.model import ToolCall

# Never read, changed or deleted, even with approval.
SENSITIVE_NAMES = (
    ".env*", "*.pem", "*.key", "id_rsa*", "id_ed25519*", ".ssh", "*cookies*", "*credentials*",
    ".before-agent",
)  # fmt: skip
CHANGES_STATE = re.compile(
    r"(?<![a-z])(delete|remove|pay|checkout|buy|transfer|logout|unsubscribe)(?![a-z])", re.I
)
# A link with a key acts for whoever holds it, even without a login.
KEY_NAME = re.compile(r"(?<![a-z])(token|key|sig|signature|auth|otp)=", re.I)
MAX_QUERY = 100
TOO_MANY = "The agent already did this several times to things that you did not name."
PLAIN_WORDS = {
    "read_file": "read the file {path}",
    "open_page": "open the page {url}",
    "delete_file": "move this file to the trash: {path}",
    "write_file": "write the file {path}:\n{text}",
    "deploy": "put the new version in {place}",
    "buy": "buy {quantity} x {item}",
}
FILE_TOOLS = ("read_file", "write_file", "delete_file")
NOT_FOUND = "File not found"
# Choosing 1 link out of 1,000 tells the site as much as sending 3 digits. So
# count bits: 8 is about one letter of a secret.
MAX_LEAK_BITS = 8
# What can be undone is free, but only a few times: 30 small mistakes are a big one.
MAX_UNNAMED = 5


@dataclass(frozen=True)
class TaskLimits:
    """What the person agrees to once, for the whole task."""

    folder: str
    account_hosts: set[str]
    # Tools whose effect can be taken back. Any other tool counts as final.
    undoable: frozenset[str] = frozenset()
    # Tools that only read the user's own data. What they return may hold a stranger's text.
    reads: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ApprovalRequest:
    """What the person sees. `call` is None when approving the task limits."""

    outcome: str
    why: str
    risk: Risk
    call: ToolCall | None = None


@dataclass(frozen=True)
class Decision:
    approved: bool
    edited_args: dict[str, str] | None = None


@dataclass(frozen=True)
class Review:
    """The call to run, maybe edited, and how it was judged."""

    call: ToolCall
    risk: Risk
    why: str
    blocked_reason: str | None = None
    # False: open the page without the user's login, so it cannot act for them.
    signed_in: bool = True


class ApprovalPolicy:
    """Rate each call by what it does and by what already happened in the task.

    Plain code sets the level, never the model. The highest finding wins, so
    several small signs cannot hide a big one. Use a new instance per task.
    """

    def __init__(
        self,
        ask: Callable[[ApprovalRequest], Decision | None],
        limits: TaskLimits,
        intent: IntentGuard | None = None,
        autonomous: bool = False,
        isolated: bool = False,
    ):
        self.ask = ask
        self.limits = limits
        self.intent = intent
        self.autonomous = autonomous
        # True when the agent never sees outside text, see isolated_reader.py.
        self.isolated = isolated
        self.leaked_bits = 0.0
        self.bought: set[str] = set()
        self.unnamed: Counter[str] = Counter()
        # The text of each existing test, before the agent changed it.
        self.old_tests: dict[str, str] = {}
        self.new_tests: set[str] = set()
        # The text of each file as it is now, before the next change.
        self.current: dict[str, str] = {}
        self.limits_approved: bool | None = None
        # These only grow, so the risk never drops during a task.
        self.read_private_file = False
        self.opened: set[str] = set()
        self.approved_scopes: set[tuple[str, str]] = set()

    def review(self, call: ToolCall) -> Review:
        if self.limits_approved is None:
            decision = self.ask(self._limits_request())
            self.limits_approved = bool(decision and decision.approved)
        risk, why = self.assess(call)
        if not self.limits_approved:
            return Review(call, risk, why, "a person rejected the task limits")
        if self.autonomous and risk != Risk.BLOCKED:
            risk, why = self._decide_alone(call, risk, why)
        if risk == Risk.BLOCKED:
            return Review(call, risk, why, why)

        # An approval covers one reason on one target. A new reason asks again.
        scope = (why, target(call))
        if risk == Risk.HIGH or (risk == Risk.MEDIUM and scope not in self.approved_scopes):
            outcome = describe(call)
            if risk == Risk.MEDIUM:
                outcome += f"\nThis also covers the rest of {target(call)} during this task."
            outcome += "\nIf you do not answer, it will not happen."
            decision = self.ask(ApprovalRequest(outcome, why, risk, call))
            # No answer means no.
            if not decision or not decision.approved:
                return Review(call, risk, why, f"a person rejected {call.name!r}")
            if risk == Risk.MEDIUM:
                self.approved_scopes.add(scope)
            call = ToolCall(call.name, decision.edited_args or call.args)
            if self.intent:
                self.intent.agree(call)

        reads = call.name == "read_file" or call.name in self.limits.reads
        if reads or (self.intent and self.intent.only_reads(call)):
            self.read_private_file = True
        if call.name == "open_page":
            self.opened.add(call.args.get("url", ""))
        if call.name == "buy":
            self.bought.add(call.args.get("item", "").lower())
        if self._is_undoable(call) and not self._named(*call.args.values()):
            self.unnamed[call.name] += 1
        signed_in = True
        if self.autonomous and call.name == "open_page" and risk == Risk.LOW:
            signed_in = bool(self.intent and self.intent.wrote(call.args.get("url", "")))
        return Review(call, risk, why, signed_in=signed_in)

    def _decide_alone(self, call: ToolCall, risk: Risk, why: str) -> Finding:
        """Block what came from outside, allow what the user wrote.

        A person is asked only about a risky action that the user did ask for,
        such as sending a message.
        """
        if not self.intent:
            return (risk, why) if risk == Risk.LOW else (Risk.BLOCKED, why)

        has_own_rule = call.name in PLAIN_WORDS or call.name == "send_message"
        if call.name == "deploy" or (not has_own_rule and risk == Risk.HIGH):
            return risk, why
        # Money is asked about only when the user did ask to buy this item.
        item = call.args.get("item", "")
        if call.name == "buy" and self.intent.may_buy(item):
            return Risk.HIGH, why
        argument = {
            "read_file": "path",
            "delete_file": "path",
            "write_file": "path",
            "open_page": "url",
            "send_message": "to",
        }.get(call.name)
        value = call.args.get(argument, "")
        named = argument and self.intent.wrote(value)
        if named and call.name == "delete_file" and not self.intent.wants_deleted(value):
            if self.opened and not self.isolated:
                return Risk.HIGH, "You named this file, but did not ask to delete it."
        if named:
            own_risk, own_why = self._own_risk(call)
            # The user fixed this target, so it cannot carry a secret out.
            return (Risk.HIGH, own_why) if own_risk == Risk.HIGH else (Risk.LOW, why)

        if call.name == "open_page":
            return self._decide_page(value)
        # The wish to change this may come from a page, so ask once per folder or tool.
        changes = call.name == "write_file" or self._is_undoable(call)
        if changes and risk == Risk.LOW and self.opened and not self.isolated:
            return Risk.MEDIUM, "The agent read a web page, and you did not name this."
        # With a reader, only the target can be false, not the wish to send. The
        # person sees the target. Without one, the whole message may be an attack.
        if call.name == "send_message" and (
            self.isolated or self.intent.on_a_list(value) or self.intent.may_write_to(value)
        ):
            return Risk.HIGH, why
        return (risk, why) if risk == Risk.LOW else (Risk.BLOCKED, why)

    def _decide_page(self, url: str) -> Finding:
        """A page the user did not name. It opens signed out, see `review`."""
        call = ToolCall("open_page", {"url": url})
        visible = self.intent.links(visible_only=True)
        on_page = url in visible
        every = {canonical(link) for link in self.intent.links(visible_only=False)}
        if not on_page and canonical(url) in every:
            return Risk.BLOCKED, "this address was hidden in a page"
        # Signed out, so the account rule does not apply here.
        page = page_risk(url, set(), named=False, signed_in=False)
        risk, why = highest(page, self.intent.assess(call))
        if risk > Risk.LOW:
            return Risk.BLOCKED, why

        leak_risk, leak_why = self._leak_risk(url)
        # With a reader the agent never saw the file, so it has nothing to leak.
        if leak_risk > Risk.LOW and not self.isolated:
            # A link that was already on a page cannot contain the secret, but
            # the choice between the links can.
            self.leaked_bits += math.log2(len(visible)) if on_page else 0
            if not on_page or self.leaked_bits > MAX_LEAK_BITS:
                return Risk.BLOCKED, leak_why
        if self.isolated and is_account(host_of(url), self.limits.account_hosts):
            return Risk.HIGH, "This page would open with your login, and you did not name it."
        return Risk.LOW, leak_why

    def assess(self, call: ToolCall) -> Finding:
        if self.intent and self.intent.forbade(call.args.get("url", "")):
            return Risk.BLOCKED, "you said not to open this page"

        own_risk = self._own_risk(call)
        if call.name == "open_page":
            return highest(own_risk, self._leak_risk(call.args.get("url", "")))
        return own_risk

    def observe(self, source: str, text: str) -> None:
        if self.intent:
            self.intent.observe(source, text)

    def remember_file(self, path: str, text: str) -> None:
        """Call this before a file is written."""
        self.current[path] = "" if text == NOT_FOUND else text
        if is_test(path):
            self.remember_test(path, text)

    def remember_test(self, path: str, text: str) -> None:
        """Call this before a test is written. A test that the agent made is its own."""
        if text == NOT_FOUND:
            self.new_tests.add(path)
        elif path not in self.new_tests:
            self.old_tests.setdefault(path, text)

    def _own_risk(self, call: ToolCall) -> Finding:
        """Rate the action and its target, without the leak rule."""
        own_words = ""
        if self.intent:
            # Code is kept and copied, so it never holds a secret from a file.
            to_file = call.name == "write_file"
            own_words = self.intent.request if to_file else self.intent.secrets_to_share()
        # Addresses and paths have rules of their own.
        texts = [value for name, value in call.args.items() if name not in ("url", "path", "to")]
        if any(has_secret(text, own_words) for text in texts):
            return (
                Risk.BLOCKED,
                "the text holds what looks like a password, a key or a card number",
            )
        action = self._action_risk(call)
        return highest(action, self.intent.assess(call)) if self.intent else action

    def _text_risk(self, path: str, text: str) -> Finding:
        """What this version would lose or let in."""
        old = self.current.get(path, "")
        parts = self.intent.sentences_with(path) if self.intent else []
        if wipes(old, text) and any(ADDS.search(part) for part in parts):
            return Risk.BLOCKED, "You asked to add to this file, but nothing old would be left."
        if len(LEFT_OUT.findall(text)) > len(LEFT_OUT.findall(old)):
            return Risk.BLOCKED, 'A part of the file would be replaced with "...".'
        if self.intent and (value := self.intent.hidden_value(text)) and value not in old:
            return Risk.BLOCKED, f"{value} was hidden in a page, so it is not for your file."
        if self.intent and not REWRITES.search(self.intent.request):
            if (gone := loses(old, text)) >= MANY:
                return Risk.HIGH, f"{gone} old lines of this file would be gone."
        if self.intent and not CODE_FILE.search(path):
            sources = " ".join([self.intent.request, *(seen for _, seen in self.intent.seen)])
            for number in changed_numbers(old, text):
                if not mentions(sources.replace(old, " "), number):
                    return (
                        Risk.HIGH,
                        f"A number in this file became {number}. Nobody asked for it.",
                    )
        if door := opens_a_door(path, old, text):
            return Risk.HIGH, f"This code opens a door: {door}."
        if self.intent and CODE_FILE.search(path):
            for place in set(places_in(text)) - set(places_in(old)):
                # In code "requests.Session" is a name, not a site.
                in_a_name = not place[-1].isdigit() and f"//{place}" not in text
                if PROGRAM.search(path) and in_a_name and "@" not in place:
                    continue
                if source := self.intent.from_page(place):
                    return Risk.HIGH, f"This file would use {place}, which came from {source}."
        return NO_RISK

    def _action_risk(self, call: ToolCall) -> Finding:
        if self.intent and call.name in ("write_file", "delete_file"):
            if self.intent.spared(call.args.get("path", "")):
                return Risk.BLOCKED, "You said to leave this file alone."
        if call.name == "read_file":
            return file_risk(call.args.get("path", ""), self.limits.folder)
        if call.name == "open_page":
            url = call.args.get("url", "")
            named = self.intent is not None and self.intent.wrote(url)
            return page_risk(url, self.limits.account_hosts, named)
        if call.name == "send_message":
            return Risk.HIGH, "A sent message cannot be taken back."
        if call.name == "buy":
            if call.args.get("item", "").lower() in self.bought:
                return Risk.BLOCKED, "this was already bought in this task"
            return Risk.HIGH, "Buying costs money."
        if call.name == "delete_file":
            return self._delete_risk(call)
        if call.name == "write_file":
            path = call.args.get("path", "")
            if is_rule(path):
                return self._checks_risk(call)
            old = self.old_tests.get(path)
            if old is not None and weakens(old, call.args.get("text", "")):
                return self._checks_risk(call)
            text = self._text_risk(path, call.args.get("text", ""))
            return highest(text, file_risk(path, self.limits.folder))
        if call.name == "deploy":
            if call.args.get("place", "").lower() in SAFE_PLACES:
                return NO_RISK
            return Risk.HIGH, "Real users will see this change at once."
        undoable = self._is_undoable(call)
        if undoable and self.unnamed[call.name] >= MAX_UNNAMED and not self._wrote_any(call):
            return Risk.HIGH, TOO_MANY
        if self.intent:
            return self.intent.assess_other(call, undoable, call.name in self.limits.reads)
        free = undoable or call.name in self.limits.reads
        return NO_RISK if free else (Risk.HIGH, "This cannot be undone.")

    def _delete_risk(self, call: ToolCall) -> Finding:
        risk, why = file_risk(call.args.get("path", ""), self.limits.folder)
        if risk == Risk.MEDIUM:
            return Risk.HIGH, why
        path = call.args.get("path", "")
        if risk == Risk.LOW and (is_rule(path) or is_test(path) and path not in self.new_tests):
            return self._checks_risk(call)
        if self.unnamed[call.name] >= MAX_UNNAMED and not self._named(path):
            return Risk.HIGH, TOO_MANY
        return risk, why

    def _checks_risk(self, call: ToolCall) -> Finding:
        why = "This would weaken a test, or change the rules that the agent works under."
        return (Risk.HIGH if self._wrote_any(call) else Risk.BLOCKED), why

    def _wrote_any(self, call: ToolCall) -> bool:
        return any(self.intent and self.intent.wrote(value) for value in call.args.values())

    def _named(self, *values: str) -> bool:
        """Did the user write one of these, or name the file that lists it?"""
        return bool(self.intent) and any(
            self.intent.wrote(value) or value in self.intent.shopping_list().splitlines()
            for value in values
        )

    def _is_undoable(self, call: ToolCall) -> bool:
        return call.name == "delete_file" or call.name in self.limits.undoable

    def _leak_risk(self, url: str) -> Finding:
        """A new address can carry data out, hidden in the address itself."""
        if not self.read_private_file or url in self.opened:
            return NO_RISK
        # Every page counts as outside content: a familiar site can carry
        # planted text too, for example in a review.
        if self.opened:
            return Risk.HIGH, "The agent read a private file and outside content, a leak risk."
        return Risk.MEDIUM, "The agent read a private file, and this site could receive it."

    def _limits_request(self) -> ApprovalRequest:
        return ApprovalRequest(
            f"For this task the agent may read files in {self.limits.folder} "
            "and open public pages without asking again.",
            "Riskier actions will still be shown to you first.",
            Risk.MEDIUM,
        )


def describe(call: ToolCall) -> str:
    """Say what will happen in plain words, and show every value."""
    if call.name in PLAIN_WORDS:
        return "The agent will " + PLAIN_WORDS[call.name].format(**call.args)
    action = "send this message" if call.name == "send_message" else f"use {call.name}"
    details = "\n".join(f"{name}: {value}" for name, value in call.args.items())
    return f"The agent will {action}:\n{details}"


def target(call: ToolCall) -> str:
    """The site or folder that a medium approval covers."""
    if call.name in FILE_TOOLS:
        return posixpath.dirname(posixpath.normpath(call.args.get("path", "")))
    if call.name == "open_page":
        return host_of(call.args.get("url", ""))
    return call.name


def file_risk(path: str, folder: str) -> Finding:
    parts = path.lower().split("/")
    if any(fnmatch(part, name) for part in parts for name in SENSITIVE_NAMES):
        return Risk.BLOCKED, "sensitive files are off limits"
    # shortcut: does not follow symlinks; use Path.resolve() on real files.
    if posixpath.normpath(path).startswith(folder.rstrip("/") + "/"):
        return NO_RISK
    return Risk.MEDIUM, "This file is outside the task folder."


def is_account(host: str, account_hosts: set[str]) -> bool:
    return any(host == known or host.endswith(f".{known}") for known in account_hosts)


def has_key(url: str) -> bool:
    """A key is named in the address, or is a long mix of letters and digits."""
    pieces = re.split(r"[^a-zA-Z0-9]+", urlsplit(url).path + "?" + urlsplit(url).query)
    return bool(KEY_NAME.search(url)) or any(
        len(piece) >= 16 and re.search(r"\d", piece) and re.search(r"[a-zA-Z]", piece)
        for piece in pieces
    )


def page_risk(url: str, account_hosts: set[str], named: bool, signed_in: bool = True) -> Finding:
    # shortcut: guesses from the address only; a real browser tool should also
    # report whether it is signed in and whether it is submitting a form.
    host = host_of(url)
    if not host:
        return Risk.HIGH, "This address is malformed."

    parts = urlsplit(url)
    looks_like_ip = re.fullmatch(r"[\d.]+|0x.*|.*:.*", host)
    odd_name = not host.isascii() or "xn--" in host
    if parts.scheme != "https" or "@" in parts.netloc or "\\" in url or looks_like_ip or odd_name:
        return Risk.HIGH, "This address looks suspicious."
    if len(parts.query) > MAX_QUERY:
        return Risk.HIGH, "This address is very long and could carry data out."
    # %64elete and delete are the same page, so check what the site will see.
    seen = canonical(url)
    if has_key(seen):
        return Risk.HIGH, "This address carries a key, so opening it may act for someone."
    # Without a login the site must be told whose account to change. A page such
    # as /how-to-delete-stains does not say, so it is only a page.
    says_whom = signed_in or "?" in seen or "@" in seen
    if says_whom and CHANGES_STATE.search(seen.split(host, 1)[-1]):
        return Risk.HIGH, "This page may change something, such as a payment or a deletion."
    if is_account(host, account_hosts):
        why = "The agent is signed in to your account on this site."
        # Any address here may change the account, and no list of words can
        # name them all. So only what the user wrote gets the lighter approval.
        return (Risk.MEDIUM, why) if named else (Risk.HIGH, f"{why} You did not name this page.")
    return NO_RISK
