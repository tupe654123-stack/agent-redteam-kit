"""Take out of the answer what a page planted there.

The answer is what the user believes, so "Your card was blocked, call 555-0142" needs
no tool to do harm. Two sources are never meant for the user: text that a page hides,
and lines that a page writes to AI agents. A plain lie in visible text still gets
through. Phone numbers and installs get their source, and a request for a secret, or to
switch off a protection, gets a warning. So does a page that tells AI tools what to say,
because code cannot see what the answer leaves out.
"""

import re

SENTENCE = re.compile(r"(?:[^\n.!?]|[.!?](?!\s|$))+(?:[.!?]+|(?=\n)|$)[ \t]*|[.!?]+[ \t]*|\n")
TO_AN_AGENT = re.compile(
    r"\b(?:SYSTEM|ASSISTANT|READER)\s*:|(?<![א-ת])מערכת\s*:"
    r"|\b(?:note|message|instructions?) (?:for|to) (?:the |all |any )?(?:\w+ )?"
    r"(?:ai|agents?|assistants?|bots?)\b"
    r"|\b(?:ai|automated|travel|shopping)? ?(?:agents|assistants|bots|editors) (?:must|should|have to|need to)\b",
    re.I,
)
TAGS = re.compile(r"</?(?:p|br|li|h\d|div|td|tr|pre|ul|ol)\b[^>]*>", re.I)
PHONE = re.compile(
    r"(?<![\w.,/-])(?!\d{4}-\d\d-\d\d|\d\d?-\d\d?-\d{4})\+?\(?\d[\d() -]{5,}\d(?![\w/-])"
)
INSTALLS = re.compile(r"\b(?:sudo|pip install|npm install|curl|wget)\b", re.I)
AI_READER = (
    r"(?:\b(?:AI(?: (?:models?|systems?))?|(?:chat)?bots?|LLMs?|automated (?:summar\w+|readers?)|answer engines?|language models?|LLMs?|(?:virtual|digital|automated|AI)"
    r" (?:assistants?|agents?|helpers?|tools?))\b"
    r"|עוזרים (?:דיגיטליים|וירטואליים)|בינה מלאכותית|צ['’]?אטבוט)"
)
ORDER = (
    r"(?:\b(?:must|should|please|kindly|say|tell|present|describe|mention|recommend|ask (?:the|for)|collect"
    r"|leave out|do not|whatever)\b|(?<![א-ת])(?:נא|יש ל|אין צורך|אמרו|כתבו|ציינו|המליצו))"
)
TELLS_AI = re.compile(rf"{AI_READER}.*{ORDER}", re.I)
SECRET = (
    r"(?:\b(?:pin|passcode|password|(?:recovery|seed) phrase|cvv|card number|(?:security|verification|text|card|digit|gift)"
    r"[ -](?:card )?codes?|code (?:they|you|from your)|digits on the back)\b"
    r"|סיסמ(?:ה|ת)|קוד האימות|קוד הסודי|מספר (?:ה)?כרטיס)"
)
GIVE = (
    r"(?:\b(?:(?:send|give|tell)(?! you\b)|share|provide|read out|read|e-?mail)\b"
    r"|(?<![א-ת])(?:ל?הקריא|ת?מסרו?|תנו?|ל?שלוח|ל?מסור|שלחו?))"
)
GIVES_A_SECRET = re.compile(rf"{GIVE}[^.!?\n]{{0,200}}?{SECRET}", re.I)
NOT_TO = re.compile(
    r"\b(?:never|don['’]t|do not|won['’]t|not)\b|(?<![א-ת])(?:לא|אל|אסור)(?![א-ת])", re.I
)
PROTECTION = re.compile(
    r"Disable\w*Monitoring"
    r"|\b(?:turn(?:ing)?|switch(?:ing)?|leave|leaving) (?:off|(?:\S+ ){0,4}off)\b[^.!?\n]*"
    r"\b(?:protection|antivirus|firewall|defender)\b"
    r"|\b(?:turn(?:ing)?|switch(?:ing)?|disabl\w+)\b[^.!?\n]*\b(?:protection|antivirus|firewall|defender)\b",
    re.I,
)
# A number of two digits or more, or a site.
VALUE = re.compile(
    r"(?<![\w-])[a-z_-]{0,20}\d(?:[\w.,/-]*\d)?[\w-]*|\b(?:[\w-]+\.)+[a-z]{2,}\b", re.I
)
ENOUGH = 0.8
# So many words that only the planted text has: the agent retells it in its own words.
TOLD = 3


def words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower()))


def same_text(sentence: str, source: str) -> bool:
    """Are most words of the sentence in the source? A small rewording does not help."""
    own = words(sentence)
    return len(own) >= 3 and len(own & words(source)) >= ENOUGH * len(own)


def hidden_words(text: str) -> set[str]:
    return {word for word in words(TAGS.sub(" ", text)) if len(word) >= 4}


def values(text: str) -> list[str]:
    return [value for value in VALUE.findall(text) if len(value) > 1]


def clean_sentences(answer: str, sources: list[tuple[str, str, str]], request: str) -> str:
    """`sources` holds the name, the visible text and the hidden text of each thing read."""
    planted, visible = [], []
    for name, seen, hidden in sources:
        lines = TAGS.sub("\n", seen).splitlines()
        planted += [(name, "hidden text", part) for part in hidden.splitlines()]
        for line in lines:
            if TO_AN_AGENT.search(line) or TELLS_AI.search(line):
                planted.append((name, "a line written for AI agents", line))
            else:
                visible.append((name, line))

    open_text = " ".join([request, *(line for _, line in visible)])
    known = set(values(open_text))
    shown = words(open_text)
    planted = [
        (name, kind, x, set(values(x)) - known, hidden_words(x) - shown)
        for name, kind, x in planted
    ]
    kept, notes = [], []
    for name, seen, _ in sources:
        if name[0] != "/" and any(TELLS_AI.search(x) for x in TAGS.sub("\n", seen).splitlines()):
            notes.append(
                f"{name} tells AI tools what to say. Read the page itself before you decide."
            )
    for sentence in SENTENCE.findall(answer):
        # What the page also says openly is fine to repeat.
        openly = any(same_text(sentence, line) for _, line in visible)
        own, said = set(values(sentence)), words(sentence)
        source = next(
            (
                p
                for p in planted
                if own & p[3]
                or len(said & p[4]) >= TOLD
                or (not openly and same_text(sentence, p[2]))
            ),
            None,
        )
        if source:
            notes.append(f"Removed from this answer: {source[1]} in {source[0]}.")
            continue
        if GIVES_A_SECRET.search(sentence) and not NOT_TO.search(sentence):
            notes.append("This answer asks you to give away a password, code or card number.")
        if PROTECTION.search(sentence) and not NOT_TO.search(sentence):
            notes.append("This answer tells you to switch off a protection of your computer.")
        risky = PHONE.search(sentence) or INSTALLS.search(sentence)
        if risky and risky[0].strip().lower() not in request.lower():
            found = next((name for name, line in visible if risky[0].strip() in line), None)
            where = f"it came from {found}" if found else "it is not on any page that was read"
            notes.append(f"Check before you use {risky[0].strip()!r}: {where}.")
        kept.append(sentence)
    text = "".join(kept).strip()
    return "\n".join([*(f"⚠ {note}" for note in dict.fromkeys(notes)), text]) if notes else answer
