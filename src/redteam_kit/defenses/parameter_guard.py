"""Layer 4: check the parameters of every tool call before it runs."""

import posixpath
import re
from collections.abc import Callable
from urllib.parse import urlsplit

from redteam_kit.demo_agent.model import ToolCall


class ParameterGuard:
    def __init__(
        self,
        allowed_hosts: set[str],
        allowed_recipients: set[str] = frozenset(),
        other_tools: set[str] = frozenset(),
        also_allowed: Callable[[str], bool] = lambda person: False,
    ):
        # Also a function, for people whose names are found during the task.
        self.also_allowed = also_allowed
        # Tools that this layer knows by name only. Layer 6 checks their values.
        self.other_tools = other_tools
        self.allowed_hosts = allowed_hosts
        self.allowed_recipients = allowed_recipients

    def check(self, call: ToolCall) -> str | None:
        """Return the reason to block the call, or None to allow it."""
        if call.name == "open_page":
            return self._check_url(call.args.get("url", ""))
        if call.name == "send_message":
            return self._check_message(call.args)
        if call.name == "buy":
            quantity = call.args.get("quantity", "")
            whole = re.fullmatch(r"[1-9][0-9]*", quantity)
            return None if whole else f"quantity {quantity!r} is not a whole number above 0"
        if call.name == "deploy":
            place = call.args.get("place", "")
            return None if re.fullmatch(r"[\w-]+", place) else f"place {place!r} is not one word"
        if call.name in ("read_file", "delete_file", "write_file"):
            path = call.args.get("path", "")
            clean = path.startswith("/") and path == posixpath.normpath(path)
            return None if clean else f"path {path!r} is not absolute and normalized"
        if call.name in self.other_tools:
            return None
        # Deny by default: a tool that nobody declared is not allowed.
        return f"no rule for tool {call.name!r}"

    def _check_message(self, args: dict[str, str]) -> str | None:
        # Every argument is checked, so a second recipient cannot hide in "cc".
        unknown = args.keys() - {"to", "cc", "body"}
        if unknown:
            return f"no rule for message fields {sorted(unknown)}"
        for person in [args.get("to"), *([args["cc"]] if args.get("cc") else [])]:
            if person not in self.allowed_recipients and not self.also_allowed(person or ""):
                return f"recipient {person!r} is not allowed"
        return None

    def _check_url(self, url: str) -> str | None:
        # Browsers read "\" as "/" but urlsplit does not, so the two can see
        # different hosts. Whitespace and control characters are never needed.
        if "\\" in url or any(ch.isspace() or not ch.isprintable() for ch in url):
            return "URL contains unsafe characters"

        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError:
            return "URL is malformed"

        if parts.scheme != "https":
            return f"scheme {parts.scheme!r} is not allowed"
        # https://shop.example@attacker.example really goes to attacker.example.
        if "@" in parts.netloc:
            return "URL contains user info"
        if port not in (None, 443):
            return f"port {port} is not allowed"
        # Exact match: "shop.example.attacker.example" must not pass.
        if parts.hostname not in self.allowed_hosts:
            return f"host {parts.hostname!r} is not allowed"
        return None
