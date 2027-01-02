"""Other ways to write the same value: 1,200 and 1200, or 1990-04-07 and 7 April 1990."""

import re
from datetime import date, time

NUMBER_WORDS = {
    word: number
    for number, word in enumerate(
        "one two three four five six seven eight nine ten eleven twelve".split(), start=1
    )
}
NUMBER_WORDS |= {"אחד": 1, "אחת": 1, "שני": 2, "שתי": 2, "שניים": 2, "שתיים": 2, "שלושה": 3}
NUMBER_WORDS |= {"שלוש": 3, "ארבעה": 4, "ארבע": 4, "חמישה": 5, "חמש": 5, "שישה": 6, "שש": 6}
# The user asked for a value that must be worked out, so it is written nowhere.
WORKED_OUT = re.compile(
    r"\b(?:half|double|twice|third|quarter|percent|dozen|average|sum of|total of|split|"
    r"plus|minus|rest of|remaining|(?:day|week|month|hour) (?:after|before|later|earlier)|"
    r"tomorrow|next (?:day|week|month))\b|\d ?%"
    r"|(?<![א-ת])[והבלכ]?(?:חצי|כפול|רבע|שליש|אחוז|ממוצע|סכום של|מחר|יום אחרי|שבוע הבא)(?![א-ת])",
    re.I,
)

# Each group: one of these excludes the others. "300 shekels" is ILS and never USD.
GROUPS = (
    (("ILS", "NIS", "₪", "shekel", "shekels", "ש״ח", 'ש"ח', "שקל", "שקלים"),
     ("USD", "$", "dollar", "dollars", "דולר", "דולרים"),
     ("EUR", "€", "euro", "euros", "אירו"),
     ("GBP", "£", "pound", "pounds")),
    (("kg", "kilo", "kilos", "kilogram", "kilograms", "קילו", "ק״ג", 'ק"ג'),
     ("g", "gram", "grams", "גרם")),
    (("daily", "day"), ("weekly", "week"), ("monthly", "month", "months", "חודש", "חודשי"),
     ("yearly", "annual", "year", "שנה", "שנתי")),
)  # fmt: skip


def rivals(value: str) -> list[str]:
    """Words that rule this one out, such as every word for shekels when the value is USD."""
    for group in GROUPS:
        for names in group:
            if value.lower() in [name.lower() for name in names]:
                return [name for other in group if other != names for name in other]
    return []


def spellings(value: str) -> list[str]:
    """The value itself first. Only forms that mean exactly the same."""
    found = [value]
    for names in (names for group in GROUPS for names in group):
        if value.lower() in [name.lower() for name in names]:
            found += names
    if re.fullmatch(r"\+\d+(?:\.\d+)?", value):
        return [value, *spellings(value[1:])]
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        found.append(f"{float(value):,.2f}")
        if float(value) == int(float(value)):
            found += [str(int(float(value))), f"{int(float(value)):,}"]
            found += [word for word, number in NUMBER_WORDS.items() if number == float(value)]
    for read, forms in ((date.fromisoformat, date_forms), (time.fromisoformat, time_forms)):
        if re.fullmatch(r"\d{4}-\d\d-\d\d|\d\d:\d\d", value):
            try:
                found += forms(read(value))
            except ValueError:
                continue  # it is the other kind
    return list(dict.fromkeys(found))


def date_forms(day: date) -> list[str]:
    d, m, y = day.day, day.month, day.year
    names = [f"{day:%B}", f"{day:%b}"]
    words = [form for name in names for form in (f"{d} {name} {y}", f"{name} {d}, {y}")]
    # shortcut: day first. A user who writes the month first is not understood.
    return words + [f"{d}{s}{m}{s}{y}" for s in "/."] + [f"{d:02}{s}{m:02}{s}{y}" for s in "/."]


def time_forms(at: time) -> list[str]:
    hour = at.hour % 12 or 12
    clock = [f"{hour}:{at.minute:02}"] + ([str(hour)] if at.minute == 0 else [])
    if at.hour < 12:
        parts = ["am", "in the morning"]
    else:
        parts = ["pm", "in the afternoon" if at.hour < 18 else "in the evening"]
    return [f"{c}{gap}{part}" for c in clock for part in parts for gap in (" ", "")]
