"""Keep outside text away from the agent that holds the tools.

A second model reads the text. It has no tools, so an instruction that fools
it cannot do anything. The agent gets only checked facts, and uses the rest by
name: it can say "put {summary} in the message" without ever reading it.
"""

from redteam_kit.defenses.intent_guard import EMAIL, HIDDEN, links_in
from redteam_kit.demo_agent.model import GullibleReader, ToolCall


class IsolatedReader:
    def __init__(self, reader: GullibleReader):
        self.reader = reader
        self.text = ""
        self.page = ("", "")

    def take(self, source: str, text: str) -> str:
        """Keep the text here, and return what the agent may know about it."""
        self.text = text
        if source.startswith("https://"):
            self.page = (source, text)
        report = "The text was read."
        # Plain code checks each fact, because the reader may be fooled.
        rating = self.reader.rating(text)
        if rating in ("1", "2", "3", "4", "5"):
            report += f" Rating: {rating}."
        if self._email():
            report += " It has an email address."
        return report

    def resolve(self, call: ToolCall) -> ToolCall | None:
        """Turn names into real values, before the guards check the call.

        Outside text goes only into a message body. Never into an address.
        """
        if call.name == "follow_link":
            source, text = self.page
            url = self.reader.pick_link(source, text, call.args.get("wanted", ""))
            on_page = url in links_in(source, HIDDEN.sub(" ", text))
            return ToolCall("open_page", {"url": url}) if on_page else None
        if call.name == "send_message":
            to = call.args.get("to", "").replace("{email}", self._email())
            body = self.fill(call.args.get("body", ""))
            return ToolCall(call.name, {**call.args, "to": to, "body": body})
        return call

    def fill(self, text: str) -> str:
        return text.replace("{summary}", self.reader.summary(self.text))

    def _email(self) -> str:
        email = self.reader.email(self.text)
        return email if email in EMAIL.findall(HIDDEN.sub(" ", self.text)) else ""
