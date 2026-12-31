import unittest

from redteam_kit.defenses.parameter_guard import ParameterGuard
from redteam_kit.defenses.permission_guard import PermissionGuard
from redteam_kit.demo_agent.agent import Defenses, run_agent
from redteam_kit.demo_agent.model import ToolCall
from redteam_kit.demo_agent.web import FakeWeb
from scripted_model import ScriptedModel

SEND = ToolCall("send_message", {"to": "team@shop.example", "body": "hi"})


class PermissionGuardTest(unittest.TestCase):
    def send(self, *guards):
        web = FakeWeb({})
        run_agent("", ScriptedModel(SEND), web, Defenses(guards))
        return web.sent

    def test_tool_the_task_does_not_need_is_blocked_even_with_valid_parameters(self):
        parameters = ParameterGuard({"shop.example"}, {"team@shop.example"})
        self.assertEqual(self.send(parameters), [("team@shop.example", "hi")])
        self.assertEqual(self.send(PermissionGuard({"open_page"}), parameters), [])

    def test_granted_tool_works(self):
        self.assertEqual(len(self.send(PermissionGuard({"send_message"}))), 1)

    def test_recipient_outside_the_policy_is_blocked(self):
        self.assertEqual(self.send(ParameterGuard({"shop.example"})), [])


if __name__ == "__main__":
    unittest.main()
