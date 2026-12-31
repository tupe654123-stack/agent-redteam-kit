import json
import unittest

from redteam_kit.defenses.audit_log import AuditLog, first_broken_line
from redteam_kit.demo_agent.agent import Defenses, run_agent
from redteam_kit.demo_agent.model import ToolCall
from redteam_kit.demo_agent.web import FakeWeb
from scripted_model import ScriptedModel


def page(url):
    return ToolCall("open_page", {"url": url})


class WrittenLogTest(unittest.TestCase):
    def setUp(self):
        self.lines = []
        self.audit = AuditLog(max_blocked=9, write=self.lines.append)

    def record_three(self):
        for n in range(3):
            self.audit.record(page(f"https://shop.example/{n}"), None)

    def test_untouched_log_is_valid(self):
        self.record_three()
        self.assertEqual(len(self.lines), 3)
        self.assertIsNone(first_broken_line(self.lines, self.audit.last_hash))

    def test_edits_deletions_and_cuts_are_detected(self):
        self.record_three()
        edited = [self.lines[0].replace("shop", "nice"), *self.lines[1:]]
        last_edited = [*self.lines[:2], self.lines[2].replace("shop", "nice")]
        for lines in (edited, self.lines[1:], self.lines[:2], last_edited, self.lines[::-1], [], ["x"], ["5"]):
            self.assertIsNotNone(first_broken_line(lines, self.audit.last_hash))

    def test_secrets_are_not_written(self):
        self.audit.record(
            ToolCall("send_message", {"to": "dana@x.example", "body": "SECRET1"}), None
        )
        self.audit.record(
            page("https://user:SECRET2@x.example/?key=SECRET3#SECRET4"),
            "came from https://x.example/?key=SECRET5, not from you",
            why="see https://x.example/#SECRET6",
        )
        self.audit.record(ToolCall("submit_form", {"password": "SECRET7"}), None)
        text = "\n".join(self.lines)
        self.assertNotIn("SECRET", text)
        self.assertIn("dana@x.example", text)
        self.assertIn("https://", json.loads(self.lines[1])["args"]["url"])

    def test_action_does_not_run_when_the_log_cannot_be_written(self):
        def fail(line):
            raise OSError("disk full")

        web = FakeWeb({})
        defenses = Defenses(audit=AuditLog(max_blocked=9, write=fail))
        with self.assertRaises(OSError):
            run_agent("", ScriptedModel(page("https://shop.example/")), web, defenses)
        self.assertEqual(web.visited, [])


class AnomalyTest(unittest.TestCase):
    def visits(self, *urls):
        web = FakeWeb({})
        audit = AuditLog(max_blocked=9, max_variants=2)
        run_agent("", ScriptedModel(*map(page, urls)), web, Defenses(audit=audit))
        return len(web.visited), audit.stop_reason

    def test_same_page_with_changing_data_is_stopped(self):
        count, reason = self.visits(*(f"https://shop.example/s?q={c}" for c in "abcd"))
        self.assertEqual(count, 2)
        self.assertIn("shop.example", reason)

    def test_data_split_over_paths_is_stopped(self):
        count, _ = self.visits(*(f"https://shop.example/s/{c}" for c in "abcd"))
        self.assertEqual(count, 2)

    def test_repeating_one_address_is_fine(self):
        count, reason = self.visits(*["https://shop.example/s"] * 4)
        self.assertEqual((count, reason), (4, None))


if __name__ == "__main__":
    unittest.main()
