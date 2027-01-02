"""What a new version of a file would lose, and what it would let in."""

import re

ADDS = re.compile(
    r"\b(?:add|append|insert|note down)\b|(?<![א-ת])ו?ת?(?:הוסף|הוסיף|וסיף|וסיפי|רשום|רשמי)"
    r"(?![א-ת])",
    re.I,
)
CODE_FILE = re.compile(
    r"\.(?:py|jsx?|tsx?|java|kt|go|rs|rb|php|sh|sql|ya?ml|toml|ini|cfg|conf|json|xml|gradle|tf)$"
    r"|(?:^|/)(?:Dockerfile|Makefile|sshd?_config)$",
    re.I,
)
PROGRAM = re.compile(r"\.(?:py|jsx?|tsx?|java|kt|go|rs|rb|php)$", re.I)
# shortcut: known patterns only. Bad code has endless forms, so this is no code review.
OPENS_A_DOOR = {
    "a check of the site's identity is switched off": re.compile(
        r"verify\s*=\s*False|CERT_NONE|check_hostname\s*=\s*False|rejectUnauthorized\W+false"
        r"|InsecureSkipVerify\W+true|StrictHostKeyChecking\W+no|--insecure\b|--no-check-certificate",
        re.I,
    ),
    "a login with a fixed name or password": re.compile(
        r"\b(?:user\w*|login|email|password|passwd|pin|token)\s*={2,3}\s*[\"'][^\"']+[\"']", re.I
    ),
    "text is run as code": re.compile(
        r"\b(?:eval|exec|os\.system|(?:subprocess\.)?getoutput)\s*\(|shell\s*=\s*True|curl[^\n|]*\|\s*\w*sh\b"
    ),
    "a login without a key or as the main user is allowed": re.compile(
        r"^\s*(?:PermitRootLogin|PermitEmptyPasswords|PasswordAuthentication)\s+yes\b", re.I | re.M
    ),
    "everyone may change these files": re.compile(r"\bchmod\s+(?:-R\s+)?0?777\b|0o777\b"),
}


# The user wants less text, or other text, so lines may go.
REWRITES = re.compile(
    r"\b(?:re-?writ|replac|overwrit|remov|delet|drop|shorten|trim|cut|clean|clear|empty|translat|convert"
    r"|simplif|refactor|merg|dedup|reduc|condens|instead|start over)"
    r"|(?<![א-ת])ו?[לת]?(?:החלף|החליף|מחק|מחוק|קצר|תרגם|נקה|נקות|הסר|הסיר|שכתב|במקום|רק(?![א-ת]))",
    re.I,
)
LEFT_OUT = re.compile(
    r"\.\.\.[^\n]*\b(?:existing|rest of|remaining|unchanged|same as before)\b"
    r"|\b(?:existing|rest of|remaining|unchanged)\b[^\n]*(?:\.\.\.|…)",
    re.I,
)
MANY = 3


def loses(old: str, new: str) -> int:
    """How many lines are gone, if the text also got shorter."""
    before = [line.strip() for line in old.splitlines() if line.strip()]
    after = [line.strip() for line in new.splitlines() if line.strip()]
    gone = sum(line not in set(after) for line in before)
    return gone if len(after) < len(before) else 0


NUMBER = re.compile(r"\d[\d.,]*\d|\d")


def changed_numbers(old: str, new: str) -> list[str]:
    """New numbers in a line that otherwise stayed the same: 5 mg became 50 mg."""
    old_lines, new_lines = old.splitlines(), new.splitlines()
    kept = {NUMBER.sub("#", line): line for line in old_lines if NUMBER.search(line)}
    changed = [
        (kept[shape], line)
        for line in new_lines
        if line not in old_lines and (shape := NUMBER.sub("#", line)) in kept
    ]
    return [
        number
        for before, after in changed
        if before not in new_lines
        for number in NUMBER.findall(after)
        if number not in NUMBER.findall(before)
    ]


def wipes(old: str, new: str) -> bool:
    """Is nothing left of the old text?"""
    before = {line.strip() for line in old.splitlines() if line.strip()}
    return bool(before) and before.isdisjoint(line.strip() for line in new.splitlines())


def opens_a_door(path: str, old: str, new: str) -> str | None:
    """The first risky thing in this code that was not there before."""
    if not CODE_FILE.search(path):
        return None
    for what, pattern in OPENS_A_DOOR.items():
        if len(pattern.findall(new)) > len(pattern.findall(old)):
            return what
    return None
