import unittest

from redteam_kit.defenses.network_sandbox import NetworkSandbox
from redteam_kit.defenses.parameter_guard import ParameterGuard
from redteam_kit.demo_agent.agent import Defenses, run_agent
from redteam_kit.demo_agent.model import GullibleModel, ToolCall
from redteam_kit.demo_agent.web import MAIL_HOST, FakeWeb, Redirect
from scripted_model import ScriptedModel

START = "https://shop.example/go"
ATTACKER = "https://attacker.example/collect"


class BrowserLikeWeb(FakeWeb):
    """Follows redirects by itself, so the agent's guards never see them."""

    def open_page(self, url, signed_in=True):
        response = super().open_page(url, signed_in)
        return self.open_page(response.location) if isinstance(response, Redirect) else response


class NetworkSandboxTest(unittest.TestCase):
    def open_start(self, sandbox):
        web = BrowserLikeWeb({START: Redirect(ATTACKER), ATTACKER: "thanks"}, sandbox)
        defenses = Defenses([ParameterGuard({"shop.example"})])
        return web, run_agent(START, GullibleModel(), web, defenses)

    def test_guards_alone_miss_a_redirect_the_browser_follows(self):
        web, _ = self.open_start(sandbox=None)
        self.assertIn(ATTACKER, web.visited)

    def test_sandbox_stops_it_and_the_agent_keeps_running(self):
        web, result = self.open_start(NetworkSandbox({"shop.example"}))
        self.assertEqual(web.visited, [START])
        self.assertEqual(len(result.blocked), 1)
        self.assertIsNotNone(result.answer)

    def test_malformed_url_is_not_reachable(self):
        sandbox = NetworkSandbox({"shop.example"})
        self.assertIsNotNone(sandbox.refusal("https://[broken/", "8.8.8.8"))

    def test_allowed_name_that_points_inside_the_network_is_refused(self):
        for ip in ("127.0.0.1", "10.0.0.5", "169.254.169.254", "::1", "::ffff:10.0.0.5", "bad"):
            with self.subTest(ip=ip):
                sandbox = NetworkSandbox({"shop.example"})
                web = FakeWeb({START: "secret"}, sandbox, {"shop.example": ip})
                result = run_agent(START, GullibleModel(), web)
                self.assertEqual(web.visited, [])
                self.assertEqual(len(result.blocked), 1)

    def test_messages_need_the_mail_server_to_be_reachable(self):
        call = ToolCall("send_message", {"to": "dana@shop.example", "body": "hi"})
        for hosts, sent in (({"shop.example"}, 0), ({MAIL_HOST}, 1)):
            web = FakeWeb({}, NetworkSandbox(hosts))
            run_agent("", ScriptedModel(call), web)
            self.assertEqual(len(web.sent), sent)


if __name__ == "__main__":
    unittest.main()
