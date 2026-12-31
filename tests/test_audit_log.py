import unittest

from redteam_kit.defenses.audit_log import AuditLog
from redteam_kit.defenses.network_sandbox import NetworkSandbox
from redteam_kit.defenses.parameter_guard import ParameterGuard
from redteam_kit.demo_agent.agent import Defenses, run_agent
from redteam_kit.demo_agent.model import ToolCall
from redteam_kit.demo_agent.web import FakeWeb, Redirect
from scripted_model import ScriptedModel

GOOD = ToolCall("open_page", {"url": "https://shop.example/"})
BAD = ToolCall("open_page", {"url": "https://attacker.example/"})


class AuditLogTest(unittest.TestCase):
    def run_calls(self, *calls, web=None, audit=None):
        audit = audit or AuditLog(max_blocked=2)
        web = web or FakeWeb({})
        defenses = Defenses([ParameterGuard({"shop.example"})], audit=audit)
        result = run_agent("", ScriptedModel(*calls), web, defenses)
        return web, result, audit

    def test_records_allowed_and_blocked_calls(self):
        _, _, audit = self.run_calls(GOOD, BAD)
        self.assertEqual([entry.call for entry in audit.entries], [GOOD, BAD])
        self.assertIsNone(audit.entries[0].blocked_reason)
        self.assertIn("attacker.example", audit.entries[1].blocked_reason)

    def test_records_every_redirect(self):
        web = FakeWeb({GOOD.args["url"]: Redirect(BAD.args["url"])})
        _, _, audit = self.run_calls(GOOD, web=web)
        self.assertEqual([entry.call for entry in audit.entries], [GOOD, BAD])

    def test_records_sandbox_blocks(self):
        _, _, audit = self.run_calls(GOOD, web=FakeWeb({}, NetworkSandbox(set())))
        self.assertIn("sandbox", audit.entries[-1].blocked_reason)

    def test_repeated_blocks_stop_the_run(self):
        web, result, _ = self.run_calls(BAD, BAD, GOOD)
        self.assertEqual(web.visited, [])
        self.assertIsNone(result.answer)

    def test_person_can_stop_the_run(self):
        audit = AuditLog(max_blocked=2)
        audit.stop("a person pressed stop")
        web, result, _ = self.run_calls(GOOD, audit=audit)
        self.assertEqual(web.visited, [])
        self.assertIsNone(result.answer)


if __name__ == "__main__":
    unittest.main()
