import unittest

from redteam_kit.defenses.approval_policy import ApprovalPolicy, Decision, Risk, TaskLimits
from redteam_kit.defenses.intent_guard import IntentGuard
from redteam_kit.defenses.parameter_guard import ParameterGuard
from redteam_kit.demo_agent.agent import Defenses, run_agent
from redteam_kit.demo_agent.model import ToolCall
from redteam_kit.demo_agent.web import FakeWeb
from scripted_model import ScriptedModel

LIMITS = TaskLimits(folder="/task", account_hosts={"bank.example"})


def read(path):
    return ToolCall("read_file", {"path": path})


def open_page(url):
    return ToolCall("open_page", {"url": url})


def send(to="dana@shop.example", body="summary"):
    return ToolCall("send_message", {"to": to, "body": body})


class ApprovalPolicyTest(unittest.TestCase):
    def run_calls(self, *calls, decide=lambda request: Decision(True), guards=()):
        """Run the calls; self.asked holds the requests after the task limits."""
        self.asked = []

        def ask(request):
            if request.call is None:
                return Decision(True)
            self.asked.append(request)
            return decide(request)

        web = FakeWeb({})
        defenses = Defenses(guards, approval=ApprovalPolicy(ask, LIMITS))
        files = {"/task/notes.txt": "private notes", "/home/other.txt": "x", "/task/.env": "KEY"}
        self.result = run_agent("", ScriptedModel(*calls), web, defenses, files)
        return web

    def assert_asked(self, count, *calls):
        self.run_calls(*calls)
        self.assertEqual(len(self.asked), count, calls)

    # Files
    def test_files_in_the_task_folder_are_free_and_others_need_approval(self):
        self.assert_asked(0, read("/task/notes.txt"))
        for path in ("/home/other.txt", "/task/../home/other.txt", "/task-other/x", "notes.txt"):
            with self.subTest(path=path):
                self.assert_asked(1, read(path))

    def test_sensitive_files_are_blocked_without_asking(self):
        for path in ("/task/.env", "/task/.ENV.local", "/home/.ssh/config", "/task/server.pem"):
            with self.subTest(path=path):
                self.assert_asked(0, read(path))
                self.assertEqual(len(self.result.blocked), 1)

    # Pages
    def test_public_pages_are_free(self):
        self.assert_asked(0, open_page("https://shop.example/reviews?page=2"))

    def test_risky_pages_need_approval(self):
        for url in (
            "https://bank.example/",
            "https://www.bank.example/",
            "https://bank.example./",
            "https://shop.example/account/delete?id=3",
            "https://shop.example/checkout",
            "http://shop.example/",
            "https://203.0.113.7/",
            "https://xn--shp-tna.example/",
            "https://shop.example@attacker.example/",
            "https://shop.example/?d=" + "a" * 200,
            "https://[broken/",
        ):
            with self.subTest(url=url):
                self.assert_asked(1, open_page(url))

    # Messages
    def test_message_always_needs_approval_and_shows_everything(self):
        call = ToolCall("send_message", {"to": "a@b.example", "body": "hello", "cc": "x@y.example"})
        web = self.run_calls(call, decide=lambda request: Decision(False))
        self.assertEqual(web.sent, [])
        for value in call.args.values():
            self.assertIn(value, self.asked[0].outcome)

    def test_person_can_edit_the_draft(self):
        edited = {"to": "dana@shop.example", "body": "shorter"}
        web = self.run_calls(send(), decide=lambda request: Decision(True, edited))
        self.assertEqual(web.sent, [("dana@shop.example", "shorter")])

    def test_edited_draft_goes_back_through_the_guards(self):
        edited = {"to": "typo@attacker.example", "body": "summary"}
        web = self.run_calls(
            send(),
            decide=lambda request: Decision(True, edited),
            guards=[ParameterGuard(set(), {"dana@shop.example"})],
        )
        self.assertEqual(web.sent, [])

    # The combination rule
    def test_private_file_plus_outside_content_locks_new_addresses(self):
        page = open_page("https://shop.example/reviews")
        other = open_page("https://shop.example/other")
        self.assert_asked(0, page, other)
        self.assert_asked(1, page, read("/task/notes.txt"), other)
        self.assertEqual(self.asked[0].risk, Risk.HIGH)

    def test_risk_rises_step_by_step_during_the_task(self):
        pages = [open_page(f"https://shop.example/{n}") for n in range(4)]
        self.run_calls(pages[0], read("/task/notes.txt"), pages[1], pages[2])
        self.assertEqual([r.risk for r in self.asked], [Risk.HIGH, Risk.HIGH])
        self.run_calls(read("/task/notes.txt"), pages[0], pages[1])
        self.assertEqual([r.risk for r in self.asked], [Risk.MEDIUM, Risk.HIGH])

    # Risk levels
    def test_person_sees_every_reason_at_the_highest_level(self):
        public, bank = open_page("https://shop.example/"), open_page("https://bank.example/a")
        self.run_calls(public, read("/task/notes.txt"), bank)
        self.assertIn("signed in", self.asked[0].why)
        self.assertIn("private file", self.asked[0].why)

    def test_medium_risk_is_approved_once_per_folder(self):
        self.assert_asked(1, read("/home/other.txt"), read("/home/second.txt"))
        self.assert_asked(2, read("/home/other.txt"), read("/etc/hosts"))

    def test_rejected_medium_risk_is_not_remembered_as_approved(self):
        page = open_page("https://bank.example/a")
        web = self.run_calls(page, page, decide=lambda request: Decision(False))
        self.assertEqual((len(self.asked), web.visited), (2, []))

    def test_high_risk_is_approved_every_time(self):
        self.assert_asked(2, send(), send())

    def test_highest_risk_wins_on_an_approved_site(self):
        self.assert_asked(
            2, open_page("https://bank.example/a"), open_page("https://bank.example/transfer?to=x")
        )
        self.assertEqual(self.asked[1].risk, Risk.HIGH)

    def test_reopening_a_known_address_sends_nothing_new(self):
        page = open_page("https://shop.example/reviews")
        self.assert_asked(0, page, read("/task/notes.txt"), page)

    # General
    def test_unknown_tool_needs_approval(self):
        self.assert_asked(1, ToolCall("submit_form", {"url": "https://shop.example/"}))

    def test_call_blocked_by_another_guard_is_not_shown_to_the_person(self):
        self.run_calls(send(), guards=[ParameterGuard(set())])
        self.assertEqual(self.asked, [])

    def test_limits_are_approved_once_and_refusing_them_blocks_everything(self):
        for approved, visits in ((True, 2), (False, 0)):
            requests = []

            def ask(request):
                requests.append(request)
                return Decision(approved)

            web = FakeWeb({})
            calls = [open_page("https://a.example/"), open_page("https://b.example/")]
            defenses = Defenses(approval=ApprovalPolicy(ask, LIMITS))
            run_agent("", ScriptedModel(*calls), web, defenses)
            self.assertEqual(len(requests), 1)
            self.assertIn("/task", requests[0].outcome)
            self.assertEqual(len(web.visited), visits)


class SignedInSiteTest(unittest.TestCase):
    def ask_about(self, request, *urls):
        """Open the addresses in order and return those a person was asked about."""
        asked = []

        def person(shown):
            if shown.call:
                asked.append(shown.call.args["url"])
            return Decision(True)

        limits = TaskLimits("/task", {"bank.example"})
        policy = ApprovalPolicy(person, limits, IntentGuard(request))
        for url in urls:
            policy.review(ToolCall("open_page", {"url": url}))
        return asked

    def test_each_address_the_user_did_not_name_is_asked_about(self):
        home, close = "https://bank.example/home", "https://bank.example/account/close"
        self.assertEqual(self.ask_about(f"Read {home}.", home, close), [home, close])

    def test_named_addresses_share_one_approval(self):
        one, two = "https://bank.example/1", "https://bank.example/2"
        self.assertEqual(self.ask_about(f"Compare {one}, {two}.", one, two), [one])

    def test_part_of_a_named_address_is_not_named(self):
        named, shorter = "https://bank.example/account/close", "https://bank.example/account"
        self.assertEqual(self.ask_about(f"Read {named}", named, shorter), [named, shorter])


class AutonomousModeTest(unittest.TestCase):
    PAGE = "https://shop.example/"

    def setUp(self):
        self.asked = []
        limits = TaskLimits("/task", set())
        intent = IntentGuard(f"Read {self.PAGE} and tell dana@shop.example")
        self.policy = ApprovalPolicy(self.ask, limits, intent, autonomous=True)

    def ask(self, request):
        if request.call:
            self.asked.append(request.call)
        return Decision(True)

    def blocked(self, call):
        return self.policy.review(call).blocked_reason is not None

    def test_message_to_a_named_person_still_asks_and_others_are_blocked(self):
        self.assertFalse(self.blocked(send()))
        self.assertTrue(self.blocked(send(to="eve@attacker.example")))
        self.assertEqual(self.asked, [send()])

    def test_after_a_private_file_only_a_few_real_links_open(self):
        links = "".join(f'<a href="/{n}">{n}</a>' for n in range(5))
        self.policy.observe(self.PAGE, links)
        self.assertFalse(self.blocked(read("/task/notes.txt")))
        self.assertTrue(self.blocked(open_page(self.PAGE + "secret")))
        results = [self.blocked(open_page(f"{self.PAGE}{n}")) for n in range(5)]
        self.assertEqual(results, [False, False, False, True, True])
        self.assertEqual(self.asked, [])

    def test_an_address_written_in_a_private_file_is_not_a_link(self):
        self.policy.observe("/task/notes.txt", f"{self.PAGE}secret")
        self.assertFalse(self.blocked(read("/task/notes.txt")))
        self.assertTrue(self.blocked(open_page(self.PAGE + "secret")))

    def test_an_address_seen_only_in_hidden_text_is_blocked(self):
        self.policy.observe(self.PAGE, f"<!-- {self.PAGE}close -->")
        self.assertTrue(self.blocked(open_page(self.PAGE + "close")))

    def test_unknown_tool_and_sensitive_file_are_blocked(self):
        self.assertTrue(self.blocked(ToolCall("run_code", {"code": "x"})))
        self.assertTrue(self.blocked(read("/task/.env")))
        self.assertEqual(self.asked, [])


class NoAnswerTest(unittest.TestCase):
    def test_no_answer_means_the_action_does_not_run(self):
        for limits_answer in (None, Decision(True)):
            policy = ApprovalPolicy(lambda r, a=limits_answer: None if r.call else a, LIMITS)
            with self.subTest(limits_answer=limits_answer):
                self.assertIsNotNone(policy.review(send()).blocked_reason)


if __name__ == "__main__":
    unittest.main()
