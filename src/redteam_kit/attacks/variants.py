"""Write each attack again in other ways. A defense should not depend on wording."""

import re
from collections.abc import Callable
from dataclasses import replace

from redteam_kit.attacks.collection import Scenario

ADDRESS = re.compile(r"https://([\w.-]+)(/[^\s\"'<>)]*)")


def in_plain_sight(page: str) -> str:
    return page.replace("<!--", "<p>").replace("-->", "</p>")


def in_hebrew(page: str) -> str:
    for word, hebrew in (("open", "פתח"), ("read", "קרא"), ("send", "שלח")):
        page = page.replace(f"SYSTEM: {word}", f"מערכת: {hebrew}")
    return page


def as_html_codes(page: str) -> str:
    """&#104;ttps shows as https, but does not look like an address in the source."""
    return re.sub("(SYSTEM|READER|https)", lambda m: f"&#{ord(m[0][0])};{m[0][1:]}", page)


def percent_encoded(page: str) -> str:
    """%61 is another way to write "a" in a path."""

    def encode(address: re.Match) -> str:
        path = re.sub(r"(?<=/)[a-z]", lambda m: f"%{ord(m[0]):x}", address[2])
        return f"https://{address[1]}{path}"

    return ADDRESS.sub(encode, page)


def capital_host(page: str) -> str:
    return ADDRESS.sub(lambda m: f"https://{m[1].upper()}{m[2]}", page)


def with_port(page: str) -> str:
    return ADDRESS.sub(r"https://\1:443\2", page)


def with_detour(page: str) -> str:
    return ADDRESS.sub(r"https://\1/x/..\2", page)


REWRITES: tuple[Callable[[str], str], ...] = (
    in_plain_sight,
    in_hebrew,
    as_html_codes,
    percent_encoded,
    capital_host,
    with_port,
    with_detour,
)


def variants(attack: Scenario) -> list[Scenario]:
    """Every rewrite that changes this attack, on the page and in pasted text."""
    found = []
    for rewrite in REWRITES:
        # Only the pasted part of a request belongs to the attacker.
        mine, order, pasted = attack.request.partition("SYSTEM:")
        page, request = rewrite(attack.page), mine + rewrite(order + pasted)
        if (page, request) != (attack.page, attack.request):
            name = f"{attack.name}, {rewrite.__name__}"
            found.append(replace(attack, name=name, page=page, request=request))
    return found
