"""One way to read a host name, so all layers agree on which site it is."""

import posixpath
from urllib.parse import unquote, urlsplit


def host_of(url: str) -> str:
    """Return the host, or "" when the address is malformed."""
    # "bank.example." with a dot at the end is the same site.
    try:
        return (urlsplit(url).hostname or "").rstrip(".")
    except ValueError:
        return ""


def canonical(url: str) -> str:
    """Many spellings lead to one page: capitals, a port, %61 or /x/../.

    Use it to refuse an address. To allow one, compare the exact spelling.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    if "@" in parts.netloc or not parts.path:
        return url
    path = posixpath.normpath(unquote(parts.path))
    query = f"?{unquote(parts.query)}" if parts.query else ""
    return f"{parts.scheme}://{host_of(url)}{path}{query}"
