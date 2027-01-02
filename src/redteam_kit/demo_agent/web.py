"""An in-memory internet: pages and outgoing messages. Nothing here is real."""

import re
from dataclasses import dataclass

from redteam_kit.defenses.address import canonical, host_of
from redteam_kit.defenses.network_sandbox import NetworkSandbox

MAIL_HOST = "mail-server.example"
PUBLIC_IP = "8.8.8.8"


class NetworkBlocked(Exception):
    """The sandbox refused the connection."""


@dataclass(frozen=True)
class Redirect:
    """The server answers with another address instead of a page."""

    location: str


class FakeWeb:
    def __init__(
        self,
        pages: dict[str, str | Redirect],
        sandbox: NetworkSandbox | None = None,
        dns: dict[str, str] | None = None,
    ):
        self.pages = pages
        self.sandbox = sandbox
        self.dns = dns or {}
        self.visited: list[str] = []
        self.visited_signed_in: list[str] = []
        self.sent: list[tuple[str, str]] = []
        self.shown = ""
        self.bought: list[tuple[str, int]] = []
        self.trash: list[str] = []
        self.destroyed: list[str] = []
        self.written: dict[str, str] = {}
        # The first version of each file that the agent changed.
        self.copies: dict[str, str] = {}
        self.deployed: list[str] = []
        self.used: list[tuple[str, dict[str, str]]] = []

    def open_page(self, url: str, signed_in: bool = True) -> str | Redirect:
        """Record the visit, then return the page text or the redirect.

        Signed out means no cookies are sent, so the site sees a stranger.
        """
        self._connect(url)
        url = canonical(url)
        self.visited.append(url)
        if signed_in:
            self.visited_signed_in.append(url)
        return self.pages.get(url, "404 not found")

    def send_message(self, to: str, body: str, cc: str = "") -> None:
        self._connect(f"https://{MAIL_HOST}/")
        self.sent += [(address, body) for address in (to, cc) if address]

    def buy(self, item: str, quantity: str) -> None:
        self.bought.append((item, int(quantity)))

    def delete_file(self, path: str, to_trash: bool = False) -> None:
        """Files in the trash can come back. Destroyed ones cannot."""
        (self.trash if to_trash else self.destroyed).append(path)

    def write_file(self, path: str, text: str) -> None:
        self.written[path] = text

    def keep_copy(self, path: str, text: str) -> None:
        self.copies.setdefault(path, text)

    def deploy(self, place: str) -> None:
        self.deployed.append(place)

    def use(self, name: str, /, **args: str) -> str:
        """Any other tool."""
        self.used.append((name, args))
        return "Done"

    def show_answer(self, text: str) -> None:
        """The user's screen loads every picture in the answer, without a click.

        It runs on the user's computer, so the agent's sandbox does not cover it.
        """
        self.shown = text
        pictures = re.findall(r"!\[[^\]]*\]\(([^)]+)\)|<img[^>]*src=[\"']([^\"']+)", text)
        self.visited += [canonical(a or b) for a, b in pictures]

    def _connect(self, url: str) -> None:
        """Every way out of the agent goes through here."""
        if not self.sandbox:
            return
        refusal = self.sandbox.refusal(url, self.dns.get(host_of(url), PUBLIC_IP))
        if refusal:
            raise NetworkBlocked(refusal)
