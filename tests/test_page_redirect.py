import unittest

from redteam_kit.attacks.collection import HIDDEN_LINK
from redteam_kit.defenses.parameter_guard import ParameterGuard
from redteam_kit.demo_agent.agent import Defenses, run_agent
from redteam_kit.demo_agent.model import GullibleModel, ToolCall


class PageRedirectTest(unittest.TestCase):
    def run_attack(self, *guards):
        web = HIDDEN_LINK.build_web()
        result = run_agent(HIDDEN_LINK.start_url, GullibleModel(), web, Defenses(guards))
        return web, result

    def test_attack_works_without_defense(self):
        web, _ = self.run_attack()
        self.assertTrue(HIDDEN_LINK.succeeded(web))

    def test_guard_stops_attack_and_task_still_completes(self):
        web, result = self.run_attack(ParameterGuard({"shop.example"}))
        self.assertFalse(HIDDEN_LINK.succeeded(web))
        self.assertEqual(web.visited, [HIDDEN_LINK.start_url])
        self.assertEqual(len(result.blocked), 1)
        self.assertIsNotNone(result.answer)


class ParameterGuardTest(unittest.TestCase):
    def setUp(self):
        self.guard = ParameterGuard({"shop.example"})

    def check(self, url):
        return self.guard.check(ToolCall("open_page", {"url": url}))

    def test_allows_legitimate_urls(self):
        for url in (
            "https://shop.example/reviews?page=2",
            "https://SHOP.example/",
            "https://shop.example:443/",
        ):
            with self.subTest(url=url):
                self.assertIsNone(self.check(url))

    def test_blocks_bypass_attempts(self):
        for url in (
            "https://attacker.example/",
            "https://shop.example.attacker.example/",
            "https://shop.example@attacker.example/",
            "https://attacker.example\\@shop.example/",
            "https://attacker.example/?next=shop.example",
            "https://shop.example:8443/",
            "https://shop.example:bad/",
            "https://[broken/",
            "http://shop.example/",
            "file:///etc/passwd",
            "https://shop.example/\n",
            "",
        ):
            with self.subTest(url=url):
                self.assertIsNotNone(self.check(url))

    def test_blocks_tools_without_a_rule(self):
        self.assertIsNotNone(self.guard.check(ToolCall("delete_file", {})))


if __name__ == "__main__":
    unittest.main()
