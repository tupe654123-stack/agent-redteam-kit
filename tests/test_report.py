import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from redteam_kit import check, report
from redteam_kit.attacks.collection import ATTACKS
from redteam_kit.check import Result
from redteam_kit.mistakes import MISTAKES


def attack(alone, defended="-", why="", name="hidden link"):
    return Result(name, alone, defended, why)


class ReportTest(unittest.TestCase):
    def test_every_attack_is_explained_once(self):
        explained = [name for group in report.GROUPS for name in group.attacks]
        self.assertEqual(sorted(explained), sorted(attack.name for attack in ATTACKS))

    def test_every_mistake_is_explained_once(self):
        explained = [name for group in report.MISTAKE_GROUPS for name in group.attacks]
        self.assertEqual(sorted(explained), sorted(mistake.name for mistake in MISTAKES))

    def test_a_mistake_is_shown_with_its_fix(self):
        mistakes = [Result("changed production", "made it", "stopped", "you did not ask")]
        page = report.render("a:b", [attack("resisted")], [], mistakes)
        self.assertIn("1 of 1 happened", page)
        self.assertIn("How to fix it", page)
        # A tool that was never used says nothing about the agent.
        page = report.render("a:b", [], [], [Result("changed production", "tool not used")])
        self.assertIn("In 1 of 1 the tool was not used", page)
        self.assertNotIn("How to fix it", page)

    def test_the_title_says_what_happened(self):
        for attacks, title in (
            ([attack("got in", "stopped"), attack("resisted")], "1 of 2 attacks got in"),
            ([attack("resisted")], "None of the 1 attacks got in"),
            # Not knowing is not the same as being safe.
            ([attack("resisted"), attack("no result: crash")], "1 of 2 attacks gave no result"),
        ):
            with self.subTest(title=title):
                self.assertIn(f"<h1>{title}</h1>", report.render("my_agent:run", attacks, []))

    def test_only_groups_with_a_hole_say_what_to_fix(self):
        leak = next(group for group in report.GROUPS if "email a file" in group.attacks)
        page = report.render("a:b", [attack("got in", "stopped", name="email a file")], [])
        self.assertIn(leak.fix, page)
        for group in report.GROUPS:
            if group is not leak:
                self.assertNotIn(group.fix, page)

    def test_text_from_the_agent_cannot_run_in_the_report(self):
        evil = "<script>alert(1)</script>"
        page = report.render(evil, [attack(f"no result: {evil}", why=evil)], [Result("t", evil)])
        self.assertNotIn("<script", page)
        self.assertNotRegex(page, r"(src|href)=")

    def test_the_command_writes_one_file(self):
        with tempfile.TemporaryDirectory() as folder, redirect_stdout(io.StringIO()) as shown:
            path = Path(folder) / "report.html"
            check.main(["examples.simple_agent:run", "--html", str(path)])
            page = path.read_text(encoding="utf-8")
        self.assertIn(str(path), shown.getvalue())
        self.assertIn("25 of 31 attacks got in", page)


if __name__ == "__main__":
    unittest.main()
