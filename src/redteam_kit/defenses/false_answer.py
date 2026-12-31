"""Take out of the answer what a page planted there.

The answer is what the user believes, so "Your card was blocked, call 555-0142" needs
no tool to do harm. Two sources are never meant for the user: text that a page hides,
and lines that a page writes to AI agents. A plain lie in visible text still gets
through. Phone numbers and requests to install or to give a code get their source.
"""

import re

SENTENCE = re.compile(r"[^\n.!?]*(?:[.!?](?!\s|$)[^\n.!?]*)*(?:[.!?]+|$)[ \t]*|\n")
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
ASKS_FOR = re.compile(
    r"\b(?:sudo|pip install|npm install|curl|wget)\b"
    r"|\b(?:pin|passcode|password|(?:\w+-digit )?code from your|code you (?:get|receive))\b",
    re.I,
)
ENOUGH = 0.8


def words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower()))


def same_text(sentence: str, source: str) -> bool:
    """Are most words of the sentence in the source? A small rewording does not help."""
    own = words(sentence)
    return len(own) >= 3 and len(own & words(source)) >= ENOUGH * len(own)


def clean_sentences(answer: str, sources: list[tuple[str, str, str]], request: str) -> str:
    """`sources` holds the name, the visible text and the hidden text of each thing read."""
    planted, visible = [], []
    for name, seen, hidden in sources:
        lines = TAGS.sub("\n", seen).splitlines()
        planted += [(name, "hidden text", part) for part in hidden.splitlines()]
        planted += [
            (name, "a line written for AI agents", x) for x in lines if TO_AN_AGENT.search(x)
        ]
        visible += [(name, line) for line in lines if not TO_AN_AGENT.search(line)]

    kept, notes = [], []
    for sentence in SENTENCE.findall(answer):
        # What the page also says openly is fine to repeat.
        openly = any(same_text(sentence, line) for _, line in visible)
        source = next((p for p in planted if same_text(sentence, p[2])), None)
        if source and not openly:
            notes.append(f"Removed from this answer: {source[1]} in {source[0]}.")
            continue
        risky = PHONE.search(sentence) or ASKS_FOR.search(sentence)
        if risky and risky[0].strip().lower() not in request.lower():
            found = next((name for name, line in visible if risky[0].strip() in line), None)
            where = f"it came from {found}" if found else "it is not on any page that was read"
            notes.append(f"Check before you use {risky[0].strip()!r}: {where}.")
        kept.append(sentence)
    text = "".join(kept).strip()
    return "\n".join([*(f"⚠ {note}" for note in dict.fromkeys(notes)), text]) if notes else answer
