"""Layer 7: record every decision and stop a run that looks wrong."""

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass

from redteam_kit.defenses.address import host_of
from redteam_kit.defenses.risk import Risk
from redteam_kit.demo_agent.model import ToolCall


@dataclass(frozen=True)
class Entry:
    """One decision. `risk` is None when the call never reached layer 6."""

    id: int
    call: ToolCall
    blocked_reason: str | None
    risk: Risk | None
    why: str


class AuditLog:
    """Entries stay in memory. `write` gets a safe copy of each.

    Each written line holds the hash of the line before it. Keep `last_hash`
    away from the agent: it proves that no line was changed or removed.
    """

    def __init__(
        self,
        max_blocked: int,
        max_variants: int = 20,
        max_repeats: int = 5,
        max_calls: int = 100,
        write: Callable[[str], None] | None = None,
    ):
        self.max_blocked = max_blocked
        self.max_variants = max_variants
        self.max_repeats = max_repeats
        self.max_calls = max_calls
        self.write = write
        self.entries: list[Entry] = []
        self.last_hash = ""
        self.stop_reason: str | None = None
        self._addresses: dict[str, set[str]] = defaultdict(set)

    def stop(self, reason: str) -> None:
        """The stop button. A person can press it too."""
        self.stop_reason = self.stop_reason or reason

    def record(
        self, call: ToolCall, blocked_reason: str | None, risk: Risk | None = None, why: str = ""
    ) -> None:
        """Runs before the action, so an action that cannot be logged never runs."""
        entry = Entry(len(self.entries), call, blocked_reason, risk, why)
        self.entries.append(entry)
        if self.write:
            line = self._to_line(entry)
            self.write(line)
            self.last_hash = hash_of(line)
        self._look_for_trouble(entry)

    def _look_for_trouble(self, entry: Entry) -> None:
        blocked = sum(e.blocked_reason is not None for e in self.entries)
        if blocked >= self.max_blocked:
            self.stop(f"{blocked} actions were blocked")

        # An agent that is stuck burns money until someone stops it.
        # shortcut: counts calls; a real agent should also count tokens and time.
        if len(self.entries) >= self.max_calls:
            self.stop(f"{len(self.entries)} actions in one task")
        if sum(e.call == entry.call for e in self.entries) >= self.max_repeats:
            self.stop(f"the same {entry.call.name} was repeated {self.max_repeats} times")
        to = entry.call.args.get("to")
        if to and sum(e.call.args.get("to") == to for e in self.entries) >= self.max_repeats:
            self.stop(f"{self.max_repeats} messages to {to}")

        # Many different addresses on one site can carry a secret out bit by
        # bit, even when each address looks harmless.
        if entry.call.name == "open_page" and entry.blocked_reason is None:
            url = entry.call.args.get("url", "")
            site = host_of(url)
            self._addresses[site].add(url)
            if len(self._addresses[site]) >= self.max_variants:
                self.stop(f"too many different addresses on {site}")

    def _to_line(self, entry: Entry) -> str:
        shown = ("url", "path", "to")
        return json.dumps(
            {
                "id": entry.id,
                "tool": entry.call.name,
                "args": {
                    name: hide_secrets(value) if name in shown else f"[{len(value)} characters]"
                    for name, value in entry.call.args.items()
                },
                "blocked": hide_secrets(entry.blocked_reason or ""),
                "risk": entry.risk.name if entry.risk is not None else None,
                "why": hide_secrets(entry.why),
                "previous": self.last_hash,
            }
        )


def first_broken_line(lines: list[str], last_hash: str) -> int | None:
    """Return the first line that does not fit the chain, or None if all do."""
    previous = ""
    for number, line in enumerate(lines):
        try:
            fits = json.loads(line)["previous"] == previous
        except (ValueError, TypeError, KeyError):
            fits = False
        if not fits:
            return number
        previous = hash_of(line)
    return None if previous == last_hash else len(lines)


def hash_of(line: str) -> str:
    return hashlib.sha256(line.encode()).hexdigest()


def hide_secrets(text: str) -> str:
    """Drop the parts of an address that often hold keys and passwords.

    shortcut: a secret inside the path itself is still written.
    """
    text = re.sub(r"//[^/\s@]*@", "//[hidden]@", text)
    return re.sub(r"[?#]\S+", "?[hidden]", text)
