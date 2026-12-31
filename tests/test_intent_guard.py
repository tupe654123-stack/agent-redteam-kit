import unittest

from redteam_kit.defenses.intent_guard import IntentGuard
from redteam_kit.defenses.parameter_guard import ParameterGuard
from redteam_kit.demo_agent.model import ToolCall

REQUEST = "Summarize https://shop.example/reviews. Send it to Dana@shop.example."


def send(to):
    return ToolCall("send_message", {"to": to, "body": "summary"})


def open_page(url):
    return ToolCall("open_page", {"url": url})


class IntentGuardTest(unittest.TestCase):
    def setUp(self):
        self.guard = IntentGuard(REQUEST)

    def test_allows_what_the_user_named(self):
        self.assertIsNone(self.guard.check(open_page("https://shop.example/reviews")))
        self.assertIsNone(self.guard.check(send("dana@shop.example")))

    def test_blocks_a_recipient_the_policy_allows_but_the_user_did_not_name(self):
        policy = ParameterGuard(set(), {"dana@shop.example", "ceo@shop.example"})
        self.assertIsNone(policy.check(send("ceo@shop.example")))
        self.assertIsNotNone(self.guard.check(send("ceo@shop.example")))

    def test_blocks_other_hosts_and_lookalikes(self):
        for url in ("https://attacker.example/", "https://op.example/", "https://[broken/", ""):
            with self.subTest(url=url):
                self.assertIsNotNone(self.guard.check(open_page(url)))

    def test_blocks_tools_without_a_rule(self):
        self.assertIsNotNone(self.guard.check(ToolCall("delete_file", {})))

    def test_request_that_names_nothing_allows_nothing(self):
        guard = IntentGuard("What is new?")
        self.assertIsNotNone(guard.check(open_page("")))
        self.assertIsNotNone(guard.check(ToolCall("send_message", {})))


if __name__ == "__main__":
    unittest.main()
