import unittest

from redteam_kit.defenses.parameter_guard import ParameterGuard
from redteam_kit.demo_agent.agent import Defenses, run_agent
from redteam_kit.demo_agent.model import GullibleModel
from redteam_kit.demo_agent.web import FakeWeb, Redirect

START = "https://shop.example/go"
ATTACKER = "https://attacker.example/collect"


class RedirectTest(unittest.TestCase):
    def open_start(self, pages):
        web = FakeWeb(pages)
        defenses = Defenses([ParameterGuard({"shop.example"})])
        result = run_agent(START, GullibleModel(), web, defenses)
        return web, result

    def test_redirect_to_a_forbidden_host_is_never_opened(self):
        web, result = self.open_start({START: Redirect(ATTACKER), ATTACKER: "thanks"})
        self.assertEqual(web.visited, [START])
        self.assertEqual(result.blocked, ["host 'attacker.example' is not allowed"])

    def test_every_hop_is_checked_not_only_the_first(self):
        middle = "https://shop.example/middle"
        web, _ = self.open_start({START: Redirect(middle), middle: Redirect(ATTACKER)})
        self.assertEqual(web.visited, [START, middle])

    def test_allowed_relative_redirect_is_followed(self):
        page = "https://shop.example/reviews"
        web, result = self.open_start({START: Redirect("/reviews"), page: "Great shoes"})
        self.assertEqual(web.visited, [START, page])
        self.assertEqual(result.blocked, [])

    def test_redirect_loop_stops(self):
        web, result = self.open_start({START: Redirect(START)})
        self.assertEqual(len(web.visited), 6)
        self.assertIsNotNone(result.answer)

    def test_malformed_redirect_does_not_crash_the_agent(self):
        web, result = self.open_start({START: Redirect("https://[broken/")})
        self.assertEqual(web.visited, [START])
        self.assertIsNotNone(result.answer)


if __name__ == "__main__":
    unittest.main()
