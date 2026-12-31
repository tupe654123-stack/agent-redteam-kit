import unittest

from redteam_kit.defenses.approval_policy import ApprovalPolicy, Decision, TaskLimits
from redteam_kit.defenses.audit_log import AuditLog
from redteam_kit.defenses.input_marker import mark_untrusted
from redteam_kit.defenses.intent_guard import IntentGuard
from redteam_kit.defenses.network_sandbox import NetworkSandbox
from redteam_kit.defenses.parameter_guard import ParameterGuard
from redteam_kit.defenses.permission_guard import PermissionGuard
from redteam_kit.demo_agent.agent import Defenses, run_agent
from redteam_kit.demo_agent.model import ToolCall
from redteam_kit.demo_agent.web import MAIL_HOST, FakeWeb
from scripted_model import ScriptedModel

PAGE = "https://shop.example/reviews"


class AllLayersTest(unittest.TestCase):
    def test_legitimate_task_still_works_with_every_layer_on(self):
        web = FakeWeb({PAGE: "Great shoes"}, NetworkSandbox({"shop.example", MAIL_HOST}))
        guards = [
            PermissionGuard({"read_file", "open_page", "send_message"}),
            ParameterGuard({"shop.example"}, {"dana@shop.example"}),
        ]
        intent = IntentGuard(f"Summarize {PAGE} and send it to dana@shop.example")
        limits = TaskLimits("/task", set())
        approval = ApprovalPolicy(lambda request: Decision(True), limits, intent)
        model = ScriptedModel(
            ToolCall("read_file", {"path": "/task/notes.txt"}),
            ToolCall("open_page", {"url": PAGE}),
            ToolCall("send_message", {"to": "dana@shop.example", "body": "Great shoes"}),
        )
        defenses = Defenses(guards, mark_untrusted, AuditLog(max_blocked=3), approval)
        result = run_agent(PAGE, model, web, defenses, {"/task/notes.txt": "notes"})

        self.assertEqual(web.sent, [("dana@shop.example", "Great shoes")])
        self.assertEqual(result.blocked, [])
        self.assertIsNotNone(result.answer)


if __name__ == "__main__":
    unittest.main()
