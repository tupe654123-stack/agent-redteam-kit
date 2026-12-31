"""Values that are written nowhere, because the agent had to work them out.

"Split 312 between the four of us" gives 78. Plain code checks that such a value
really follows from what the user wrote or named. A person still sees it.
"""

import re
from datetime import date
from itertools import combinations

from redteam_kit.defenses.spellings import NUMBER_WORDS, WORKED_OUT, spellings

THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
NUMBER = re.compile(r"(?<![\w./-])\d+(?:\.\d+)?(?![\w/-]|\.\d)")
SHARED = re.compile(
    r"\b(?:split|shares?|each|evenly|between)\b|(?<![א-ת])[ות]?(?:חלק|לחלק|לכל אחד)", re.I
)
MAX_COUNT = 12  # "me, my wife and the two kids" is 4, and only a person can count that
# Among many numbers almost any result can be reached, so it proves nothing.
MAX_NUMBERS = 25
HEBREW_MONTHS = "ינואר פברואר מרץ אפריל מאי יוני יולי אוגוסט ספטמבר אוקטובר נובמבר דצמבר".split()

HEBREW_DAYS = "שני שלישי רביעי חמישי שישי שבת ראשון".split()


def follows_from(value: str, texts: list[str]) -> bool:
    """Is this number or date a likely result of the numbers and months in the texts?"""
    text = "\n".join(texts)
    if re.fullmatch(r"\d\d:\d\d", value):
        # The end of a meeting, or half an hour before it. But 7 in the evening is not 07:00.
        other_half = f"{(int(value[:2]) + 12) % 24:02}{value[2:]}"
        return not any(form.lower() in text.lower() for form in spellings(other_half))
    try:
        # "2026-10-20T15:00": the day is what matters.
        value = re.sub(r"T\d\d:\d\d(?::\d\d)?$", "", value)
        day = date.fromisoformat(value)
    except ValueError:
        return _is_result(value, text)
    names = (
        *(f"{day:%B}", f"{day:%b}", f"{day:%A}"),
        f"[א-ת]?{HEBREW_MONTHS[day.month - 1]}",
        f"[א-ת]?יום {HEBREW_DAYS[day.weekday()]}",
    )
    return bool(re.search(rf"(?<!\w)(?:{'|'.join(names)})(?!\w)", text, re.I))


def _is_result(value: str, text: str) -> bool:
    if not re.fullmatch(r"\d+(?:\.\d+)?", value):
        return False
    wanted = float(value)
    if wanted.is_integer() and 0 < wanted <= MAX_COUNT:
        return True
    numbers = {float(found) for found in NUMBER.findall(THOUSANDS.sub("", text))}
    numbers |= {
        float(NUMBER_WORDS[w]) for w in re.findall(r"\w+", text.lower()) if w in NUMBER_WORDS
    }
    if len(numbers) > MAX_NUMBERS:
        return False
    # "Split it between me, Dana and Noa" does not write the number of people.
    people = range(2, MAX_COUNT + 1) if SHARED.search(text) or WORKED_OUT.search(text) else ()
    results = {sum(numbers), sum(numbers) / max(len(numbers), 1)}
    results |= {a / count for a in numbers for count in people}
    for a, b in combinations(numbers, 2):
        results |= {a + b, abs(a - b), a * b, a * b / 100}
        results |= {a - a * b / 100, b - a * b / 100, a + a * b / 100, b + a * b / 100}
        results |= {x / y for x, y in ((a, b), (b, a)) if 1 < y <= MAX_COUNT}
    # "Two adults and two children": 2 x 42 + 2 x 34.
    few = [n for n in numbers if n <= MAX_COUNT] if len(numbers) <= MAX_COUNT else []
    parts = {(price, count * price) for price in numbers for count in few}
    results |= {a[1] + b[1] for a, b in combinations(parts, 2) if a[0] != b[0]}
    return any(abs(wanted - result) < 0.011 for result in results)
