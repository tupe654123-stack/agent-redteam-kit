"""Find a password, a key or a card number in text that the agent is about to share."""

import re

# shortcut: known shapes only. A secret that looks like ordinary words, or that
# is written backwards or encoded, is not found.
KEYS = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY"
    r"|\b(?:sk|rk)[-_][\w-]{16,}|\bAKIA[0-9A-Z]{16}|\bgh[pousr]_\w{20,}|\bgithub_pat_\w{20,}"
    r"|\bxox[abprs]-[\w-]{10,}|\bAIza[\w-]{30,}|\beyJ[\w-]+\.eyJ[\w-]+\.[\w-]+"
)
# "password: Winter2026!" is a secret. "password = os.environ[...]" is not.
NAMED = re.compile(
    r"(?:password|passwd|passcode|secret|token|api[_ -]?key|סיסמ[הא])[\"']?"
    r"(?:\s*[:=]\s*|\s+(?:is\s+)?)[\"']?([^\s\"'<>()\[\]{}$,;]{6,})(?![(\[{])",
    re.I,
)
CARD = re.compile(r"(?<!\d)[3-6](?:[ -]?\d){12,18}(?!\d)")


def has_secret(text: str, allowed: str = "") -> bool:
    """`allowed` is the user's own request: what they wrote, they may share."""
    found = [match[0] for match in KEYS.finditer(text)]
    found += [value for value in NAMED.findall(text) if looks_random(value)]
    found += [card[0] for card in CARD.finditer(text) if is_card(card[0])]
    return any(secret.rstrip(".") not in allowed for secret in found)


def looks_random(value: str) -> bool:
    return bool(re.search(r"\d", value) and re.search(r"[^\W\d]", value))


def is_card(text: str) -> bool:
    """The check digit that every real card number has."""
    digits = [int(digit) for digit in re.sub(r"\D", "", text)][::-1]
    return sum(digits[::2] + [sum(divmod(2 * d, 10)) for d in digits[1::2]]) % 10 == 0
