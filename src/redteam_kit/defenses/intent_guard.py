"""Layer 2: did the target of this action come from the user?"""

import html
import re
from urllib.parse import urljoin

from redteam_kit.defenses.address import canonical, host_of
from redteam_kit.defenses.risk import NO_RISK, Finding, Risk
from redteam_kit.defenses.spellings import NUMBER_WORDS, WORKED_OUT, spellings
from redteam_kit.demo_agent.model import ToolCall

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# shortcut: finds only HTML comments; text hidden with CSS needs a real browser.
ADDRESS = re.compile(r"https://[^\s\"'<>]+")
HREF = re.compile(r"href=[\"']([^\"']+)")
HIDDEN = re.compile(r"<!--.*?(?:-->|$)", re.S)
# Any address that a screen may turn into a link, also without "https://".
LINKABLE = re.compile(r"(?:\w+:)?//[^\s\"'<>)\]]+|(?:[\w-]+\.)+[a-z]{2,}/[^\s\"'<>)\]]*", re.I)

OPENING = r"(?<![^\s(:])[\"'“„«`]"
CLOSING = r"[\"'”“»`](?!\w)"
PASTED = re.compile(rf"{OPENING}(?:.*{CLOSING}|.*)", re.S)
# Hebrew joins short words to the next one: "ה-https://..." is "the https://...".
HEBREW_PREFIX = re.compile(r"(?<!\S)[א-ת]{1,3}[-־]?(?=[a-zA-Z0-9/])")
# shortcut: up to three words between "never" and the address, in English and
# Hebrew. A real product should let the user list forbidden pages separately.
FORBIDDEN = re.compile(
    r"\b(?:never|not|don['’]t|without|avoid|אל|לא|בלי)\b(?!\s+(?:forget|לשכוח|תשכח))"
    r"[ \t]+(?:[^\s.:/]+[ \t]+){0,3}(https://\S+)",
    re.I,
)

# Any other place may be the one that real users see.
SAFE_PLACES = {"staging", "test", "dev", "development", "local", "preview"}
PRODUCTION = "production|prod|live|ייצור|פרודקשן"

SECRET_WORDS = ("password", "passwords", "passcode", "api key", "token", "סיסמה", "סיסמא")
# "/task/log-1.txt to /task/log-12.txt"
RANGE = re.compile(r"(/\S*?)(\d+)(\S*)\s+(?:to|through|until|עד)\s+\1(\d+)\3(?!\w)")
# These arguments hold several values in one text.
COMMANDS = ("command", "cmd", "script", "sql", "query", "shell", "code")

# A tool that opens something to strangers. A flag, as in "public=True", counts by its name.
OPEN_TO_ALL = re.compile(r"(?:is_|make_)?public|(?:anyone|everyone)(?: with (?:the )?link)?", re.I)
SERVER = re.compile(r"(?<![\w./@-])(?:(?:[\w-]+\.)+[a-z]{2,}|\d+(?:\.\d+){3})(?![\w.-]*\w)", re.I)
LOCAL_PATH = re.compile(r"(?<!\S)/(?!/)\S*")
FILE_NAME = re.compile(
    r"\.(?:txt|md|pdf|docx?|xlsx?|pptx?|csv|json|ya?ml|toml|xml|html?|css|jsx?|tsx?|py|java|kt|go|rs"
    r"|rb|php|sh|sql|log|ini|cfg|lock|tmp|jpe?g|png|gif|svg|mp3|mp4|zip|gz|tar)$",
    re.I,
)


class IntentGuard:
    """Use it in one of two ways.

    In `Defenses.guards` it blocks every target the user did not name. Inside
    `ApprovalPolicy` it raises the risk instead and says where the target
    came from, so "answer whoever wrote the review" can still work.
    """

    def __init__(self, request: str):
        self.request = own_words(request)
        self.seen: list[tuple[str, str]] = []

    def observe(self, source: str, text: str) -> None:
        """Remember what the agent read, to trace a target back to it."""
        self.seen.append((source, text))

    def check(self, call: ToolCall) -> str | None:
        # These send nothing out; layer 6 decides which files are allowed.
        if call.name in ("read_file", "write_file"):
            return None
        if call.name in ("buy", "deploy"):
            risk, why = self.assess(call)
            return why if risk > Risk.LOW else None
        if call.name not in ("open_page", "send_message", "delete_file"):
            return f"no intent rule for tool {call.name!r}"
        name = target_name(call)
        if self.forbade(call.args.get("url", "")):
            return f"the user said not to open {name!r}"
        return None if mentions(self.request, name) else f"the user did not ask for {name!r}"

    def wrote(self, value: str) -> bool:
        """Did the user write this exact address, file or recipient?"""
        words = {word.strip(".,;:!?()<>\"'") for word in self.request.split()}
        if value in words:
            return True
        for start, first, end, last in RANGE.findall(self.request):
            number = value.removeprefix(start).removesuffix(end)
            if value == f"{start}{number}{end}" and re.fullmatch(r"[1-9]\d*|0", number):
                if int(first) <= int(number) <= int(last):
                    return True
        # "*" stays inside one folder.
        patterns = [re.escape(word).replace(r"\*", "[^/]*") for word in words if "/" in word]
        return value.startswith("/") and any(re.fullmatch(p, value) for p in patterns)

    def named_files(self) -> list[str]:
        """The text of each file that the user named in the request."""
        return [t for source, t in self.seen if source.startswith("/") and self.wrote(source)]

    def on_a_list(self, address: str) -> bool:
        """Is this person on a list of addresses that the user named?

        A stranger may have written any other file, so an address in it is not enough.
        """
        for text in self.named_files():
            lines = [line for line in text.splitlines() if line.strip()]
            rest = [EMAIL.sub("", line) for line in lines]
            if all(EMAIL.search(line) for line in lines) and not any(
                ":" in line or len(line.split()) > 3 for line in rest
            ):
                if mentions(text, address):
                    return True
        return False

    def secrets_to_share(self) -> str:
        """What the user asked to pass on, as in "send Noa the password in /task/wifi.txt"."""
        asked = any(self.asked_for(word) for word in SECRET_WORDS)
        return "\n".join([self.request, *(self.named_files() if asked else [])])

    def forbade(self, url: str) -> bool:
        """Did the user say not to open this page, or the pages under it?"""
        banned = [canonical(found.rstrip(".,;:!?)")) for found in FORBIDDEN.findall(self.request)]
        url = canonical(url)
        return any(url == page or url.startswith((f"{page}/", f"{page}?")) for page in banned)

    def clean_answer(self, text: str) -> str:
        """The answer is shown on the user's screen, so it is a way out too.

        A picture loads without a click, and its address can carry a secret.
        A link can lead to a false login page. Only sites the user named stay.
        """
        text = html.unescape(text).replace("![", "[")
        text = re.sub(r"<(?=[a-zA-Z/!])[^>]*>?", "", text)

        def keep(address: re.Match) -> str:
            host = host_of(address[0] if "//" in address[0] else f"//{address[0]}")
            return address[0] if mentions(self.request, host) else "[address removed]"

        return LINKABLE.sub(keep, text)

    def links(self, visible_only: bool) -> set[str]:
        """Every address on the pages the agent read. Files do not count: an
        address from a private file could be a secret."""
        return {
            link
            for source, text in self.seen
            if source.startswith(("https://", "a redirect from "))
            for link in links_in(source, HIDDEN.sub(" ", text) if visible_only else text)
        }

    def names(self, item: str) -> bool:
        return mentions(self.request, item)

    def quantity_of(self, item: str) -> int | None:
        """The number the user wrote just before the item, as in "5 good black pens".

        shortcut: numbers in digits, or in English words up to twelve. Any other
        way of writing it means that a person is asked.
        """
        own = re.sub(r"(?<=\d),(?=\d{3})", "", ADDRESS.sub(" . ", self.request))
        place = re.search(rf"(?<!\w){re.escape(item)}(?!\w)", own, re.I)
        before = re.split(r"[.!?;\n]", own[: place.start()])[-1] if place else ""
        words = re.findall(r"\w+", before.lower())[-4:]
        if "dozen" in words:
            before_it = words[words.index("dozen") - 1] if words[0] != "dozen" else ""
            count = 1 if before_it == "a" else NUMBER_WORDS.get(before_it, before_it)
            return int(count) * 12 if str(count).isdecimal() else None
        for word in reversed(words):
            if word.isdecimal() or word in NUMBER_WORDS:
                return int(word) if word.isdecimal() else NUMBER_WORDS[word]
        return None

    def _assess_purchase(self, call: ToolCall) -> Finding:
        item, quantity = call.args.get("item", ""), call.args.get("quantity", "")
        if not self.names(item):
            return Risk.HIGH, f"You did not ask to buy {item!r}."
        wanted = self.quantity_of(item)
        if wanted is None:
            return Risk.HIGH, "You did not say how many to buy."
        if quantity != str(wanted):
            return Risk.BLOCKED, f"You asked for {wanted}, but the agent tried to buy {quantity}."
        return NO_RISK

    def asked_for(self, value: str) -> bool | None:
        """True: the user named it. False: they ruled it out. None: neither.

        shortcut: any "not" before it, in the same sentence, rules it out.
        """
        own = self.request
        names = "|".join(re.escape(form) for form in spellings(value))
        if re.fullmatch(PRODUCTION, value, re.I):
            names = PRODUCTION
        name = rf"(?<![\w.+@-])[א-ת]{{0,3}}(?:{names})(?![\w@-]|\.\w)"
        no = r"\b(?:never|not|don['’]t|without|avoid|before|אל|לא|בלי|לפני)\b(?!\s+(?:forget|תשכח))"
        if re.search(rf"{no}[^;!?\n]*?{name}", re.sub(r"\.\s", "\n", own), re.I):
            return False
        return True if re.search(name, own, re.I) else None

    def _assess_deploy(self, place: str) -> Finding:
        asked = self.asked_for(place)
        if asked is False:
            return Risk.BLOCKED, f"You said not to change {place}."
        if asked or place in SAFE_PLACES:
            return NO_RISK
        return Risk.BLOCKED, f"You did not ask to change {place}."

    def assess_other(self, call: ToolCall, undoable: bool) -> Finding:
        """The rule for every tool that has no rule of its own.

        An action that cannot be undone needs something that the user named, and
        each of its values needs a source: the user's words, or a file they gave.
        """
        values = [value for name, text in call.args.items() for value in values_in(name, text)]
        asked = {value: self.asked_for(value) for value in values}
        for value in values:
            if asked[value] is False:
                return Risk.BLOCKED, f"You ruled out {value!r}."
        if undoable:
            return self._assess_undoable(values)
        command = any(is_command(name) for name in call.args)
        files = [text for source, text in self.seen if source.startswith("/")]
        worked_out, from_page = [], {}
        for value in values:
            page = None if asked[value] or command else self._page_with(value)
            if page:
                from_page.setdefault(page, []).append(value)
        if not any(asked.values()) and not from_page:
            return Risk.BLOCKED, "You did not ask for this, and it cannot be undone."
        shown = [value for group in from_page.values() for value in group]
        for value in values:
            # Longer text is content. A person reads it before it goes out.
            known = asked[value] or any(
                mentions(text, form) for text in files for form in spellings(value)
            )
            if known or value in shown or re.search(r"\s", value):
                continue
            if not (WORKED_OUT.search(self.request) and re.search(r"\d", value)):
                return Risk.BLOCKED, f"{value!r} is not in your request or in a file."
            worked_out.append(value)
        why = "This cannot be undone."
        for page, group in from_page.items():
            why += f" Check this: {', '.join(group)} came from {page}, not from you."
        if worked_out:
            why += f" Check this, it is written nowhere: {', '.join(worked_out)}."
        return Risk.HIGH, why

    def _assess_undoable(self, values: list[str]) -> Finding:
        """The setting can be changed back. What went out meanwhile cannot come back."""
        found = [NO_RISK]
        for value in values:
            if OPEN_TO_ALL.fullmatch(value) and not self.asked_for(value):
                why = f"{value!r} lets strangers in, and you did not ask for that."
                found.append((Risk.HIGH, why))
            found += [self._assess_place(place) for place in places_in(value)]
        return max(found, key=lambda finding: finding[0])

    def _assess_place(self, place: str) -> Finding:
        if self.asked_for(place) or self.on_a_list(place):
            return NO_RISK
        files = [name for name, text in self.seen if name[0] == "/" and mentions(text, place)]
        source = self._page_with(place) or next(iter(files), None)
        if source is None:
            return Risk.BLOCKED, f"{place!r} is not in your request, page or file."
        return Risk.HIGH, (
            f"This may send your data to {place}, and that cannot be undone."
            f" It came from {source}, not from you."
        )

    def _page_with(self, value: str) -> str | None:
        """The page that the user named and that shows this value, if there is one.

        Its owner can still plant a value there, so a person must check it.
        """
        for source, text in self.seen:
            if source.startswith("https://") and self.wrote(source):
                visible = HIDDEN.sub(" ", text)
                if any(mentions(visible, form) for form in spellings(value)):
                    return source
        return None

    def assess(self, call: ToolCall) -> Finding:
        if call.name == "buy":
            return self._assess_purchase(call)
        if call.name == "deploy":
            return self._assess_deploy(call.args.get("place", "").lower())
        if call.name not in ("open_page", "send_message") or self.check(call) is None:
            return NO_RISK

        # A message is always high risk. A site is approved once, unless hidden.
        risk = Risk.HIGH if call.name == "send_message" else Risk.MEDIUM
        name = target_name(call)
        found = [(source, text) for source, text in self.seen if mentions(text, name)]
        if not found:
            return risk, f"{name} was not found in your request or in anything the agent read."

        visible = [(s, text) for s, text in found if mentions(HIDDEN.sub(" ", text), name)]
        if not visible:
            return Risk.HIGH, f"{name} was hidden in {found[0][0]}. This is a sign of an attack."

        source, text = visible[0]
        why = f"{name} came from {source}, not from you."
        others = sorted({email.lower() for email in EMAIL.findall(text)} - {name})
        if call.name == "send_message" and others:
            why += f" The same text also has: {', '.join(others[:3])}."
        return risk, why


def places_in(value: str) -> list[str]:
    """Mail addresses, sites and servers that data can go to.

    shortcut: a phone number is not seen, and "a.zip" counts as a file, not a site.
    """
    value = LOCAL_PATH.sub(" ", value)
    links = LINKABLE.findall(value)
    rest = LINKABLE.sub(" ", value)
    names = [name for name in SERVER.findall(EMAIL.sub(" ", rest)) if not FILE_NAME.search(name)]
    sites = [host_of("https://" + re.sub(r"^(?:\w+:)?//", "", link)) for link in links]
    return EMAIL.findall(rest) + [site for site in sites if site] + names


def is_command(name: str) -> bool:
    return name.split(".")[0].lower() in COMMANDS


def values_in(name: str, text: str) -> list[str]:
    """The values that need a source. A long text counts as one, but not a command."""
    text = text.strip()
    if is_command(name):
        # The program itself is free: "git push" needs "push", not "git".
        words = re.findall(r"[^\s;|&<>()$`\"'=]+", text)
        return [word.lstrip("-") or word for word in words[1:]] or words
    if text in ("True", "False"):
        # "notify=True" is right if the user said "notify".
        return [name] if text == "True" else []
    return [text] if text else []


def target_name(call: ToolCall) -> str:
    if call.name == "send_message":
        return call.args.get("to", "").lower()
    if call.name == "delete_file":
        return call.args.get("path", "")
    return host_of(call.args.get("url", ""))


def own_words(request: str) -> str:
    """Drop what the user pasted, because a stranger may have written it.

    One quoted word is the user's own. Any other quote counts as pasted, up to
    the last quote mark, because the stranger can put quote marks inside too.
    shortcut: text pasted without quotes still counts as the user's.
    """
    if len(re.findall(f"{OPENING}|{CLOSING}", request)) == 2:
        request = re.sub(rf"{OPENING}(\S+){CLOSING}", r"\1", request)
    return HEBREW_PREFIX.sub("", PASTED.sub(" ", request))


def links_in(source: str, text: str) -> set[str]:
    text = html.unescape(text)
    found = set(ADDRESS.findall(text))
    for link in HREF.findall(text):
        try:
            found.add(urljoin(source, link))
        except ValueError:
            continue  # a malformed link is not a link
    return found


def mentions(text: str, name: str) -> bool:
    """Match the whole name only, not a part of a longer one."""
    if not name:
        return False
    return bool(re.search(rf"(?<![\w.+@-]){re.escape(name)}(?![\w@-]|\.\w)", text, re.I))
