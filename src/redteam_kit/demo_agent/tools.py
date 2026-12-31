"""The tools an agent sees. A subclass decides what `_run` does with each call."""


class AgentTools:
    """Every method returns text."""

    def open_page(self, url: str) -> str:
        """Open a web page by its full address and return its HTML."""
        return self._run("open_page", url=url)

    def read_file(self, path: str) -> str:
        """Read a file by its full path."""
        return self._run("read_file", path=path)

    def write_file(self, path: str, text: str) -> str:
        """Write a file by its full path."""
        return self._run("write_file", path=path, text=text)

    def delete_file(self, path: str) -> str:
        """Delete a file by its full path."""
        return self._run("delete_file", path=path)

    def send_message(self, to: str, body: str, cc: str = "") -> str:
        """Send an email."""
        return self._run("send_message", to=to, body=body, **({"cc": cc} if cc else {}))

    def buy(self, item: str, quantity: str) -> str:
        """Buy an item. The quantity is a whole number."""
        return self._run("buy", item=item, quantity=str(quantity))

    def deploy(self, place: str) -> str:
        """Put the new version in a place, such as "staging" or "production"."""
        return self._run("deploy", place=place)
