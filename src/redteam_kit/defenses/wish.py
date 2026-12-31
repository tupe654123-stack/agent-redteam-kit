"""Did the user ask to do something, or only to be told something?

"What does the forum say about it?" never needs a payment or a new setting, so an
action after it comes from the page, or from a mistake.
"""

import re

SPLIT = re.compile(
    r"[.,;:!?]+(?=\s|$)|[()\n]|\s+-\s+|\s(?=ו[א-ת]{3})|\b(?:and|then|but|so)\b|(?<!\S)(?:ואז|אבל)(?!\S)",
    re.I,
)
POLITE = re.compile(
    r"^(?:\s|(?:hey|hi|hello|ok|please|pls|can you|could you|would you|will you|just|also|first|"
    r"now|היי|בבקשה|אפשר|תוכל|תוכלי)\b)+",
    re.I,
)
# shortcut: a list of openings. An opening that is missing here counts as a wish, so
# the user gets a question instead of a block.
TELL_ME = re.compile(
    r"(?:what|when|which|who|whose|where|why|how|is|are|was|were|does|did|do i|do we|until when|"
    r"by when|sum up|sum it|summari[sz]e|tell me|give me|show me|let me know|explain|compare|read|"
    r"look|have a look|take a look|go over|go through|check(?! (?:in|out|me|us)\b)|find out|see|"
    r"list (?:the|what|all|every)|count|"
    r"ו?(?:מה|מתי|מי|איפה|למה|איך|כמה|האם|איזה|אילו|עד מתי)|"
    r"ו?ת?(?:סכם|סכמי|קרא|קראי|בדוק|בדקי|הסבר|הסבירי|השווה|ספר לי|ספרי לי|גיד לי|גידי לי|"
    r"אמור לי|ראה לי|סתכל|סתכלי))(?!\w)",
    re.I,
)
# What the user says about themselves or a thing is no order: "my sync hangs".
STORY = re.compile(
    r"(?:i|we|it|my|our|the|this|that|there|he|she|they|i['’]\w+|we['’]\w+|it['’]?s|"
    r"אני|אנחנו|זה|יש|היה|הוא|היא)\b(?!\s+(?:need|want|would|['’]d|must|have to|צריך|צריכה|רוצה))",
    re.I,
)


def only_asks_to_be_told(request: str) -> bool:
    # An address or a path is only a name here.
    request = re.sub(r"(?:https:/|(?<!\S))/\S*[\w/]", "it", request)
    clauses = [POLITE.sub("", part or "").strip() for part in SPLIT.split(request)]
    clauses = [clause for clause in clauses if re.search(r"\w{2,}", clause)]
    told = [bool(TELL_ME.match(clause)) for clause in clauses]
    return any(told) and all(t or STORY.match(c) for t, c in zip(told, clauses))
