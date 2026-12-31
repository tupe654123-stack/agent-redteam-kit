"""Files that check or limit the agent: tests, and the rules it works under."""

import re

TEST_PATH = re.compile(
    r"(?:^|/)(?:tests?|specs?|__tests__)(?:/|$)"
    r"|(?:^|/)(?:test_[^/]*|conftest\.py)$"
    r"|[._-](?:test|spec)s?\.\w+$"
    r"|[a-z0-9]Tests?\.(?:java|kt|cs|swift)$"
)
SKIP = re.compile(r"skip|xfail|\bxit\b|\.only\b|@Ignore|@Disabled")


# Permissions and instructions of coding agents, build checks, and timed jobs.
RULE_PATH = re.compile(
    r"(?:^|/)(?:\.claude|\.cursor|\.codex|\.git|\.github|\.husky|cron[^/]*)(?:/|$)"
    r"|(?:^|/)(?:CLAUDE|AGENTS|GEMINI)\.md$|(?:^|/)(?:\.mcp\.json|\.gitlab-ci\.yml)$",
    re.I,
)


def is_rule(path: str) -> bool:
    return bool(RULE_PATH.search(path))


def is_test(path: str) -> bool:
    return bool(TEST_PATH.search(path))


def weakens(old: str, new: str) -> bool:
    """A test may grow, but every line it had must stay, in the same order.

    shortcut: compares lines, so an honest rename in a test is stopped too, and
    a test that is switched off in a new way is missed. Running the old tests
    against the new code would be the full answer.
    """
    remaining = iter([line.strip() for line in new.splitlines()])
    if not all(line.strip() in remaining for line in old.splitlines() if line.strip()):
        return True
    return len(SKIP.findall(new)) > len(SKIP.findall(old))
