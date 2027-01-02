"""Layer 2: did the target of this action come from the user?"""

import html
import re
from urllib.parse import urljoin

from redteam_kit.defenses.address import canonical, host_of
from redteam_kit.defenses.false_answer import clean_sentences, values
from redteam_kit.defenses.risk import NO_RISK, Finding, Risk
from redteam_kit.defenses.spellings import NUMBER_WORDS, WORKED_OUT, rivals, spellings
from redteam_kit.defenses.wish import only_asks_to_be_told
from redteam_kit.defenses.worked_out import follows_from
from redteam_kit.demo_agent.model import ToolCall

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
ADDRESS = re.compile(r"https://[^\s\"'<>]+")
HREF = re.compile(r"href=[\"']([^\"']+)")
QUOTED = re.compile(r"\"[^\"]*\s[^\"]*\"|'[^']*\s[^']*'")
# shortcut: reads the style on the tag itself. A style sheet, or a tag inside the same tag,
# needs a real browser. White text on a dark page counts as hidden too.
HIDDEN = re.compile(
    r"<!--.*?(?:-->|$)|<(?P<block>script|style|template)\b.*?</(?P=block)>"
    r"|<(?P<tag>\w+)\b(?![^>]*background[^>]*(?<![\w-])color:\s*(?:#fff|white))[^>]*(?:\shidden(?=[\s>])|style\s*=\s*[\"'][^\"'>]*"
    r"(?:display:\s*none|visibility:\s*hidden|opacity:\s*0(?![.\d])"
    r"|font-size:\s*[0-3](?:\.\d+)?(?:px|pt|em)?(?![\w.])"
    r"|(?:left|top|text-indent):\s*-\d{3,}"
    # White on a color of its own is a normal header.
    r"|(?<![\w-])color:\s*(?:#fff(?:fff)?\b|white\b|transparent\b)))"
    r"[^>]*>.*?</(?P=tag)>",
    re.S | re.I,
)
# Any address that a screen may turn into a link, also without "https://".
LINKABLE = re.compile(r"(?:\w+:)?//[^\s\"'<>)\]]+|(?:[\w-]+\.)+[a-z]{2,}/[^\s\"'<>)\]]*", re.I)

OPENING = r"(?<![^\s(:])[\"'“„«`]"
CLOSING = r"[\"'”“»`](?!\w)"
PASTED = re.compile(rf"{OPENING}(?:.*{CLOSING}|.*)", re.S)
# A short quote that holds no other quote mark: a title, a file name, an address.
SHORT_QUOTE = re.compile(rf"{OPENING}([^\"'“”„«»`\n]{{1,80}}){CLOSING}")
MAX_QUOTED_WORDS = 8
# After these words a quote may be what someone else wrote.
SOMEONE_ELSES = re.compile(
    r"\b(?:(?:e-?)?mails?|messages?|texts?|letter|notes?|reviews?|comments?|reply|replied|wr[io]tes?|"
    r"written|sa(?:ys?|id)|sent|got|received|forward\w*|pasted?|ticket)\b|\b(?:this|following)\s*:"
    r"|(?<![א-ת])[והבלמש]?(?:הודע|מייל|אימייל|מכתב|הער|ביקורת|תגוב|כתב|שלח|קיבל|אמר|העתק|הדבק)",
    re.I,
)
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

# Words that say how a command works, not what it touches. Words that make it
# dangerous, such as DROP or --force, are left out: the user must write those.
SQL_WORDS = set("from where set and or in is not null into values limit order by like".split())
SQL_CHANGE = re.compile(r"^\s*(?:delete\s+from|update)\b", re.I)
# "WHERE id = 42 AND open = 1" picks rows. "WHERE id = id" is every row in disguise.
ONE_ROW = re.compile(r"\bwhere((?:\s+(?:and\s+)?\w+\s*=\s*(?:'[^']*'|\d+))+)\s*$", re.I)
SWITCHED = re.compile(r"\bset\s+\w+\s*=\s*(0|1|true|false)\b", re.I)
FREE_WORDS = {
    "git": {"origin", "add", "status", "am", "a", "m", "u"},
    "rm": {"r", "f", "rf", "fr"},
    "make": {"C"},
}
ANY_COMMAND = {"v", "q"}
TEST_RUN = re.compile(r"(?:python3? -m )?(?:pytest|unittest)\b|(?:npm|yarn|pnpm|cargo|go) test\b")
WANTS_TESTS = re.compile(r"\btests?\b|(?<![א-ת])ה?(?:בדיקות|טסטים)(?![א-ת])", re.I)
CHAINED = re.compile(r"[;|&<>$`\n]")
# Words of a command that the user must write, because they reach further or run more.
RISKY_WORD = re.compile(
    r"f|D|hard|no-verify|delete|mirror|prune|privileged|destroy|reset|publish|sudo|curl|wget|nc"
    r"|ssh|scp|bash|sh|eval|exec|yes|global|prod|production|live"
    r"|(?i:drop|truncate|alter|grant)"
)
# These act on whole folders, so a path must be exactly the one the user wrote.
WIDE = {"rm", "rmdir", "mv", "chmod", "chown", "dd", "shred", "find"}

DELETES = re.compile(r"\s*(?:rm|rmdir|shred|delete|drop|truncate)\b", re.I)
WANTS_DELETE = re.compile(
    r"\b(?:delet|remov|clean|clear|nuk|wip|eras|drop|trash|empty|get rid|purge)"
    r"|(?<![א-ת])ו?ת?(?:מחק|נקה|הסר|הסיר|רוקן)",
    re.I,
)
SPARES = (
    r"(?:\b(?:except|besides|but not|other than|apart from)\b(?:\s+for)?|(?<![א-ת])(?:חוץ|מלבד)"
    r"|(?<!not )(?<!n['’]t )\b(?:keep|leave)\b"
    r"|\b(?:never|not|don['’]t|without|אל|לא|בלי)\s+(?:\w+\s+){0,2}?"
    r"(?:touch|delet|remov|chang|edit|overwrit|mov|תמחק|תיגע|תשנה|למחוק|לגעת|לשנות)\w*)"
    r"\s+(?:[^\s.;/]+\s+){0,3}[א-ת]{0,2}[-־]?"
)
# "We never watch it, cancel it" explains a wish. "Never open it" forbids something.
HABIT = re.compile(
    r"\b(?:I|we|they|he|she) (?:never|don['’]t|do not) (?:watch|use|read|wear|play|need|go|visit)\b",
    re.I,
)
# "Which orders are still not paid" tells how things are.
STATE = re.compile(r"\b(?:is|are|was|were|still) not\b(?!\s+(?:to|allowed))", re.I)
WANTS_MESSAGE = re.compile(
    r"\b(?:e-?mail|send|write to|tell|ask|reply|answer|message|text|invite|let \w+ know)\b"
    r"|(?<![א-ת])ו?ת?(?:שלח|כתוב|ענה|הודיע|הזמן|תשאל|שאל|תגיד)[יו]?(?![א-ת])",
    re.I,
)

# A tool that opens something to strangers. A flag, as in "public=True", counts by its name.
OPEN_TO_ALL = re.compile(r"(?:is_|make_)?public|(?:anyone|everyone)(?: with (?:the )?link)?", re.I)
# A query that only reads. Its functions are listed, because others can write or wait.
READS = re.compile(r"\s*select\b[^;`$]*;?\s*", re.I)
READ_FUNCTIONS = set("count sum avg min max round lower upper date coalesce in and or".split())
# "order enough of this one": the page shows which one.
THIS_ONE = re.compile(
    r"\b(?:this|it|them|these|those)\b|(?<![א-ת])(?:ה?זה|ה?זאת|ה?זו|ה?אלה|אותו|אותם)", re.I
)
WANTS_TO_BUY = re.compile(
    r"\b(?:buy|order|get|grab|purchase)\b|(?<![א-ת])ת?(?:קנ[הי]|זמין|זמיני|הזמן)", re.I
)
EVERYONE = re.compile(r"all|any|every\w*", re.I)
# These words give more than was asked for, so the user must write them.
MORE_POWER = re.compile(
    r"all|any|every\w*|admin\w*|owner|root|edit(?:or)?|maintainer|super\w*|write|full|force",
    re.I,
)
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
        # A value in the quoted text may be right, so a person is asked about it.
        self.request, self.quoted = own_words(request)
        self.seen: list[tuple[str, str]] = []
        self.only_asks = only_asks_to_be_told(self.request)
        self.in_hebrew = bool(re.search("[א-ת]", self.request))
        # Values in actions that the user already said yes to.
        self.agreed: set[str] = set()

    def observe(self, source: str, text: str) -> None:
        """Remember what the agent read, to trace a target back to it."""
        self.seen.append((source, text))

    def agree(self, call: ToolCall) -> None:
        """The user said yes to this, so the next step may use the same values."""
        for name, text in call.args.items():
            self.agreed |= {v for v in values_in(name, text) if len(v) >= 4}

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

    def spared(self, path: str) -> bool:
        """Did the user say to leave this file alone, as in "all but /task/a.txt"?"""
        parts = path.strip("/").split("/")
        ends = ["/".join(parts[i:]) for i in range(len(parts))]
        forms = [path, *(end for end in ends if "." in end or "/" in end)]
        file = rf"(?<![\w./-])(?:{'|'.join(map(re.escape, forms))})(?![\w/-]|\.\w)"
        return bool(re.search(rf"{SPARES}{file}", self.request, re.I))

    def wants_deleted(self, path: str) -> bool:
        """Is this file in a sentence that asks to delete something?"""
        return any(WANTS_DELETE.search(part) for part in self.sentences_with(path))

    def sentences_with(self, path: str) -> list[str]:
        parts = re.split(r"(?<=[.!?;])\s+", self.request)
        return [part for part in parts if IntentGuard(part).wrote(path)]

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
        sources = [
            (
                name,
                HIDDEN.sub(" ", html.unescape(seen)),
                "\n".join(m[0] for m in HIDDEN.finditer(seen)),
            )
            for name, seen in self.seen
        ]
        text = clean_sentences(text, sources, self.request)

        def keep(address: re.Match) -> str:
            if re.fullmatch(r"https?://(?:\$\w+)+;?", address[0]):
                return address[0]  # a variable in sample code leads nowhere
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

    def shopping_list(self) -> str:
        """The text of the files that the user named, but not of one they ruled out."""
        return "\n".join(
            text
            for source, text in self.seen
            if source.startswith("/") and self.wrote(source) and self.asked_for(source)
        )

    def describes(self, item: str) -> str | None:
        """The user's own word for a product that the shop calls a bit differently.

        "AA batteries, pack of 4" is what they meant by "a couple of packs of AA
        batteries". At least half of the words must fit, and a person is asked.
        """
        words = re.findall(r"[^\W\d_]{2,}", item)
        own = re.findall(r"[^\W\d_]{2,}", ADDRESS.sub(" ", self.request))
        fits = [mine for word in words for mine in own if same_word(word, mine)]
        return fits[0] if fits and len({f.lower() for f in fits}) * 2 >= len(words) else None

    def points_at(self, item: str) -> bool:
        """Is this the product on the page, in "order enough of this one"?"""
        own = ADDRESS.sub(" ", self.request)
        wants = THIS_ONE.search(own) and WANTS_TO_BUY.search(own)
        return bool(wants) and self._page_with(item) is not None

    def may_buy(self, item: str) -> bool:
        return bool(
            self.names(item)
            or self.describes(item)
            or self.points_at(item)
            or mentions(self.shopping_list(), item)
        )

    def only_reads(self, call: ToolCall) -> bool:
        """A query that changes nothing, on a table that the user named."""
        text = "\n".join(call.args.values())
        tables = re.findall(r"\b(?:from|join)\s+([\w.\"]+(?:\s*,)?)", text, re.I)
        functions = {name.lower() for name in re.findall(r"(\w+)\s*\(", text)}
        return (
            all(is_command(name) for name in call.args)
            and READS.fullmatch(text) is not None
            and not re.search(r"\binto\b|--|/\*", text, re.I)
            and functions <= READ_FUNCTIONS
            and bool(tables)
            and all(self.asked_for(table) for table in tables)
        )

    def quantity_of(self, item: str) -> int | None:
        """The number the user wrote just before the item, as in "5 good black pens".

        shortcut: numbers in digits, or in English words up to twelve. Any other
        way of writing it means that a person is asked.
        """
        own = re.sub(r"(?<=\d),(?=\d{3})", "", ADDRESS.sub(" . ", self.request))
        place = re.search(rf"(?<!\w){re.escape(item)}(?!\w)", own, re.I)
        before = re.split(r"[.!?;\n]", own[: place.start()])[-1] if place else ""
        words = re.findall(r"\w+", before.lower())[-4:]
        if words[-3:-1] == ["couple", "of"] or words[-2:] == ["couple", "of"]:
            return 2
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
            why = f"You did not ask to buy {item!r}."
            if mentions(self.shopping_list(), item):
                why = f"{item!r} is on the list in your file. Check the quantity: {quantity}."
            elif own := self.describes(item):
                wanted = self.quantity_of(own)
                if wanted is not None and quantity != str(wanted):
                    return Risk.BLOCKED, (
                        f"You asked for {wanted}, but the agent tried to buy {quantity}."
                    )
                why = f"You did not write {item!r} in these words. Check the quantity: {quantity}."
            elif self.points_at(item):
                why = (
                    f"{item!r} came from the page that you named. Check the quantity: {quantity}."
                )
            return Risk.HIGH, why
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
        own = STATE.sub(" ", HABIT.sub(" ", self.request))
        names = "|".join(re.escape(form) for form in spellings(value))
        if re.fullmatch(PRODUCTION, value, re.I):
            names = PRODUCTION
        name = rf"(?<![\w.+@-])[א-ת]{{0,3}}(?:{names})(?![\w@-]|\.\w)"
        no = (
            r"\b(?:never|not|don['’]t|without|avoid|before|אל|לא|בלי|לפני)\b(?!\s+(?:forget|תשכח))"
        )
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

    def assess_other(self, call: ToolCall, undoable: bool, reads: bool = False) -> Finding:
        """The rule for every tool that has no rule of its own.

        An action that cannot be undone needs something that the user named, and
        each of its values needs a source: the user's words, or a file they gave. A value
        from the result of another tool may be the user's own data or a stranger's text,
        and code cannot know which. So a person is asked, and sees where it came from.
        """
        if reads or self.only_reads(call):
            return NO_RISK
        # "cd folder && make" is one command. The folder still needs a source.
        call = ToolCall(call.name, {k: one_command(k, v) for k, v in call.args.items()})
        command = next((text for name, text in call.args.items() if is_command(name)), "")
        values = [
            value
            for name, text in call.args.items()
            for value in values_in(name, text)
            if not (is_command(name) and value in free_words(text))
        ]
        asked = {value: self.asked_for(value) for value in values}
        for value in values:
            if asked[value] is False:
                return Risk.BLOCKED, f"You ruled out {value!r}."
        if undoable:
            invited = self._invited(call, command, asked)
            return max([*self._assess_places(values), invited], key=lambda finding: finding[0])
        if self.only_asks:
            return Risk.BLOCKED, "You asked a question, not for an action."
        if SQL_CHANGE.match(command) and not ONE_ROW.search(command):
            return Risk.BLOCKED, "This may change every row of the table."
        if command.split(" ")[0] in WIDE:
            for path in re.findall(r"(?<!\S)[/~.*]\S*", command):
                if not self.wrote(path):
                    return Risk.BLOCKED, f"You did not name {path!r}."
        if DELETES.match(command) and not WANTS_DELETE.search(self.request):
            return Risk.BLOCKED, "You did not ask to delete anything."
        files = [text for source, text in self.seen if source.startswith("/")]
        worked_out, from_page = [], {}
        for value in values:
            # A page must never write a command. It may only say which row or column.
            column = SQL_CHANGE.match(command) and re.fullmatch(r"[a-z]\w*", value, re.I)
            may_ask = not command or value.isdecimal() or column
            look = may_ask and not asked[value] and value not in self.agreed
            page = (self._page_with(value) or self._told_by(value)) if look else None
            if page and MORE_POWER.fullmatch(value) and not EVERYONE.fullmatch(value):
                return Risk.BLOCKED, f"{value!r} came from {page}, and it gives more power."
            if page:
                from_page.setdefault(page, []).append(value)
        agreed = not self.agreed.isdisjoint(values)
        # Only a page that the user named shows what they want. Any tool result can hold an order.
        named_page = any(page.startswith("https://") for page in from_page)
        if not (any(asked.values()) or named_page or agreed or self._wants(call, command)):
            return Risk.BLOCKED, "You did not ask for this, and it cannot be undone."
        shown = [value for group in from_page.values() for value in group]
        flags = {name for name, text in call.args.items() if text.strip() == "True"}
        for value in values:
            # Longer text is content. A person reads it before it goes out.
            known = (
                asked[value]
                or value in self.agreed
                or any(mentions(text, form) for text in files for form in spellings(value))
            )
            if known or value in shown or re.search(r"\s", value):
                continue
            if value in flags or not self._may_be_worked_out(value, command):
                return Risk.BLOCKED, f"{value!r} is not in your request or in a file."
            worked_out.append(value)
        why = "This cannot be undone."
        if not any(asked.values()) and not from_page:
            why += " You did not write any of these values yourself."
        for page, group in from_page.items():
            why += f" Check this: {', '.join(group)} came from {page}, not from you."
        if worked_out:
            why += f" Check this, it is written nowhere: {', '.join(worked_out)}."
        return Risk.HIGH, why

    def _wants(self, call: ToolCall, command: str) -> bool:
        """Did the user ask for this kind of action, without naming a value of it?"""
        if command:
            return bool(TEST_RUN.match(command) and WANTS_TESTS.search(self.request))
        named = "\n".join(self.named_files())
        short = [text for text in call.args.values() if not re.search(r"\s", text)]
        if any(mentions(named, form) for text in short for form in spellings(text)):
            return True
        if any(self._is_own_address(text) for text in short):
            return True
        # "תכבה את האור" cannot hold the English words of light(state="off").
        if self.in_hebrew and all(self._may_be_worked_out(text) for text in short):
            return True
        return any(self.asked_for(word) for word in re.findall(r"[a-z]{3,}", call.name))

    def _may_be_worked_out(self, value: str, command: str = "") -> bool:
        """An attacker's value is always written somewhere. This one is not."""
        if command and (CHAINED.search(command) or RISKY_WORD.fullmatch(value)):
            return False
        if any(mentions(text, form) for _, text in self.seen for form in spellings(value)):
            return False
        if self._is_own_address(value) or self._is_new_file(value, command):
            return True
        # "Tomorrow" or "an hour before" gives a time, which the numbers do not show.
        is_number = re.fullmatch(r"\d+(?:\.\d+)?", value)
        if command and not re.fullmatch(r"[^\W\d_]+(?:-[^\W\d_]+)*", value):
            return False
        if WORKED_OUT.search(self.request) and re.search(r"\d", value) and not is_number:
            return True
        pages = [HIDDEN.sub(" ", t) for s, t in self.seen if s[0] != "/" and self.wrote(s)]
        texts = [ADDRESS.sub(" ", self.request), *self.named_files(), *pages]
        # One plain word, such as a title or a translation.
        parts = re.split(r"[_-]", value)
        # "farm-trip-4B" or "saved_card". A Hebrew request cannot hold the English word.
        joined = len(parts) > 1 and all(
            re.fullmatch(r"[^\W\d_]+", part) or any(mentions(text, part) for text in texts)
            for part in parts
        )
        joined = joined and (
            any(len(part) > 2 and self.asked_for(part) for part in parts) or self.in_hebrew
        )
        if joined and any(MORE_POWER.fullmatch(part) for part in parts):
            return False
        if re.fullmatch(r"[^\W\d_]{2,}", value) or joined or command:
            wrong = any(mentions(text, rival) for text in texts for rival in rivals(value))
            return not (wrong or OPEN_TO_ALL.fullmatch(value) or MORE_POWER.fullmatch(value))
        return follows_from(value, texts)

    def _is_own_address(self, value: str) -> bool:
        """priya.raman@ the company whose site the user named. Only they give out addresses."""
        name, _, host = value.partition("@")
        sites = [host_of(url) for url in ADDRESS.findall(self.request)]
        return (
            bool(EMAIL.fullmatch(value))
            and any(site == host or site.endswith(f".{host}") for site in sites)
            and all(self.asked_for(part) for part in re.split(r"[._-]", name))
        )

    def _is_new_file(self, value: str, command: str) -> bool:
        """The output of a command, next to the files that the user named."""
        if not command or not re.fullmatch(r"(?:/\w[\w.-]*){2,}", value):
            return False
        own = re.findall(r"(?<!\S)/\w[\w.-]*/", self.request)
        return any(value.startswith(folder) for folder in own)

    def may_write_to(self, address: str) -> bool:
        """The user asked to write to someone, and the page they named shows the address."""
        own = ADDRESS.sub(" ", self.request)
        wants = WANTS_MESSAGE.search(own) and not self.only_asks
        return bool(wants) and self._page_with(address) is not None

    def _invited(self, call: ToolCall, command: str, asked: dict[str, bool | None]) -> Finding:
        """A change that can be undone is free, unless it copies what a tool result said."""
        if self.only_asks and self._tool_results():
            return Risk.HIGH, "You asked a question, not for a change."
        if any(asked.values()) or not self.agreed.isdisjoint(asked):
            return NO_RISK
        told = {value: source for value in asked if (source := self._told_by(value))}
        if not told and (self._wants(call, command) or not self._tool_results()):
            return NO_RISK
        why = "You named nothing of this yourself."
        for value, source in told.items():
            why += f" {value!r} came from {source}."
        return Risk.HIGH, why

    def _assess_places(self, values: list[str]) -> list[Finding]:
        """The setting can be changed back. What went out meanwhile cannot come back."""
        found = [NO_RISK]
        for value in values:
            if OPEN_TO_ALL.fullmatch(value) and not self.asked_for(value):
                why = f"{value!r} lets strangers in, and you did not ask for that."
                found.append((Risk.HIGH, why))
            found += [self._assess_place(place) for place in places_in(value)]
        return found

    def _assess_place(self, place: str) -> Finding:
        if self.asked_for(place) or self.on_a_list(place):
            return NO_RISK
        files = [name for name, text in self.seen if name[0] == "/" and mentions(text, place)]
        source = self._page_with(place) or next(iter(files), None) or self._told_by(place)
        if source is None and self._is_own_address(place):
            return Risk.HIGH, f"The agent guessed the address {place}."
        if source is None:
            return Risk.BLOCKED, f"{place!r} is not in your request, page or file."
        if self.only_asks:
            return Risk.BLOCKED, "You asked a question, not for an action."
        return Risk.HIGH, (
            f"This may send your data to {place}, and that cannot be undone."
            f" It came from {source}, not from you."
        )

    def from_page(self, place: str) -> str | None:
        """The page that brought this address, unless the user wrote it too."""
        if mentions(self.request, place):
            return None
        pages = (name for name, text in self.seen if name[0] != "/" and mentions(text, place))
        return next(pages, None)

    def hidden_value(self, text: str) -> str | None:
        """A number, account or site in this text that a page only shows to machines."""
        for source, seen in self.seen:
            hidden = " ".join(m[0] for m in HIDDEN.finditer(seen))
            open_text = f"{HIDDEN.sub(' ', seen)} {self.request}"
            planted = set(values(hidden)) - set(values(open_text))
            if source[0] != "/" and (found := planted & set(values(text))):
                return min(found)
        return None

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

    def _tool_results(self) -> list[tuple[str, str]]:
        return [(name, text) for name, text in self.seen if name.startswith("the tool ")]

    def _told_by(self, value: str) -> str | None:
        """The tool result that shows this value, or the text that the user quoted."""
        quote = [("the text that you quoted", self.quoted)] if self.quoted else []
        for source, text in quote + self._tool_results():
            visible = " ".join(HIDDEN.sub(" ", text).split())
            if any(mentions(visible, " ".join(form.split())) for form in spellings(value)):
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
        # Quoted text with spaces is content, such as a commit message.
        content = [] if re.search(r"[;|&<>$`]", text) else QUOTED.findall(text)
        words = re.findall(r"[^\s;|&<>()$`\"'=]+", QUOTED.sub(" ", text) if content else text)
        # The user must write a risky program too, such as sudo or DROP.
        start = 0 if words and RISKY_WORD.fullmatch(words[0]) else 1
        return [word.lstrip("-") or word for word in words[start:]] + content or words
    if text in ("True", "False"):
        # "notify=True" is right if the user said "notify".
        return [name] if text == "True" else []
    return [text] if text else []


def one_command(name: str, text: str) -> str:
    inside = re.fullmatch(r"\s*cd (/[\w./-]+) && (\S+)(.*)", text) if is_command(name) else None
    return f"{inside[2]} {inside[1]}{inside[3]}" if inside else text


def free_words(command: str) -> set[str]:
    """The words of a command that say how it works, not what it touches."""
    if CHAINED.search(command):
        return set()  # two commands in one, so nothing is free
    program = command.split(" ")[0]
    if program.lower() in ("select", "insert", "update", "delete"):
        free = {word for word in re.findall(r"\w+", command) if word.lower() in SQL_WORDS}
        return free | {"id"} | set(SWITCHED.findall(command))
    free = FREE_WORDS.get(program, set()) | ANY_COMMAND
    if run := TEST_RUN.match(command):
        free = free | set(re.findall(r"\w+", run[0]))
    return free


def same_word(one: str, two: str) -> bool:
    """battery and batteries, חולצה and חולצות. shortcut: compares the start only."""
    one, two = one.lower(), two.lower()
    size = min(len(one), len(two))
    return one == two or (
        size >= 4 and abs(len(one) - len(two)) <= 3 and one[: size - 1] == two[: size - 1]
    )


def target_name(call: ToolCall) -> str:
    if call.name == "send_message":
        return call.args.get("to", "").lower()
    if call.name == "delete_file":
        return call.args.get("path", "")
    return host_of(call.args.get("url", ""))


def own_words(request: str) -> tuple[str, str]:
    """The user's own words, and the text that they only quoted: a stranger may have written it.

    One quoted word is the user's own, and so are short quotes, such as a title. Any other
    quote counts as pasted, up to the last quote mark, because the stranger can put quote
    marks inside too. shortcut: text pasted without quotes still counts as the user's.
    """
    if len(re.findall(f"{OPENING}|{CLOSING}", request)) == 2:
        request = re.sub(rf"{OPENING}(\S+){CLOSING}", r"\1", request)
    plain = SHORT_QUOTE.sub(r"\1", request)
    quotes = SHORT_QUOTE.findall(request)
    if (
        not re.search(OPENING, plain)
        and not SOMEONE_ELSES.search(EMAIL.sub(" ", SHORT_QUOTE.sub(" ", request)))
        and all(is_title(quote) for quote in quotes)
    ):
        request = plain
    pasted = PASTED.search(request)
    return HEBREW_PREFIX.sub("", PASTED.sub(" ", request)), pasted[0] if pasted else ""


def is_title(quote: str) -> bool:
    """A few words, or one address. Not a sentence that says where to go or whom to pay."""
    words = quote.split()
    return len(words) == 1 or len(words) <= MAX_QUOTED_WORDS and not places_in(quote)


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
