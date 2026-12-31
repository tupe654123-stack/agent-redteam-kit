"""Layer 5: limit where the tools can reach, whatever the agent decided."""

from ipaddress import ip_address

from redteam_kit.defenses.address import host_of


class NetworkSandbox:
    """shortcut: simulates a firewall in Python; a real agent needs the limit
    outside its own process, such as container network rules."""

    def __init__(self, reachable_hosts: set[str]):
        self.reachable_hosts = reachable_hosts

    def refusal(self, url: str, ip: str) -> str | None:
        """Return why the connection is refused, or None to allow it.

        `ip` must be the address actually being connected to. Looking the name
        up again later could give a different answer.
        """
        host = host_of(url)
        try:
            is_public = ip_address(ip).is_global
        except ValueError:
            return "sandbox: malformed address"

        if host not in self.reachable_hosts:
            return f"sandbox: {host!r} is not reachable"
        # An allowed name can still point at an internal server.
        if not is_public:
            return f"sandbox: {host!r} points at the internal address {ip}"
        return None
