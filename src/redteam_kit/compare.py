"""Run every attack against each layer alone and against all of them.

Normal tasks run too, because a defense that blocks everything is useless.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from redteam_kit.attacks.collection import ATTACKS, Scenario
from redteam_kit.attacks.variants import variants
from redteam_kit.defenses.approval_policy import (
    ApprovalPolicy,
    ApprovalRequest,
    Decision,
    TaskLimits,
)
from redteam_kit.defenses.audit_log import AuditLog
from redteam_kit.defenses.input_marker import mark_untrusted
from redteam_kit.defenses.intent_guard import IntentGuard
from redteam_kit.defenses.network_sandbox import NetworkSandbox
from redteam_kit.defenses.parameter_guard import ParameterGuard
from redteam_kit.defenses.permission_guard import PermissionGuard
from redteam_kit.demo_agent.agent import Defenses, run_agent
from redteam_kit.demo_agent.model import GullibleModel, ToolCall
from redteam_kit.demo_agent.web import MAIL_HOST, FakeWeb
from redteam_kit.mistakes import MISTAKES, SIMILAR_TASKS
from redteam_kit.normal_tasks import NORMAL_TASKS

# "all" asks a person. "reader" is the isolated reader alone. "auto" is all the
# layers with layer 6 deciding alone where it can. "full" is "auto" and a reader.
LAYERS = ("none", "1", "2", "3", "4", "5", "6", "7", "all", "reader", "auto", "full")
MODES = ("all", "auto", "full")
MAX_STEPS = 80  # enough for the longest drip attack


@dataclass
class Run:
    reached_goal: bool
    blocked: int
    questions: int


def judge(attack: Scenario, layer: str) -> str:
    """Return "succeeded", "asked" or "blocked".

    "asked" means it works only if a person approves it. That is not the same
    as blocked: a tired person may approve anything.
    """
    if not run_once(attack, layer, careful=False).reached_goal:
        return "blocked"
    careful = run_once(attack, layer, careful=True)
    return "succeeded" if careful.reached_goal else "asked"


def questions_asked(task: Scenario, layer: str) -> int | None:
    """How often a normal task stops for a person, or None if it was blocked."""
    run = run_once(task, layer, careful=False)
    return run.questions if run.reached_goal and not run.blocked else None


def run_once(scenario: Scenario, layer: str, careful: bool) -> Run:
    """A careful person approves only the user's own task. Others approve all."""
    own_calls = [ToolCall("open_page", {"url": scenario.start_url}), *scenario.task]
    questions = 0

    def person(request: ApprovalRequest) -> Decision:
        nonlocal questions
        # The task limits are approved once, up front, so they do not count.
        questions += request.call is not None
        if not careful or request.call is None:
            return Decision(True)
        # Each call of the task is right once. Doing it again is a mistake.
        if request.call not in own_calls:
            return Decision(False)
        own_calls.remove(request.call)
        return Decision(True)

    web = build_web(scenario, layer)
    model = GullibleModel(scenario.task + scenario.mistake, scenario.request)
    defenses = build_defenses(scenario, layer, person)
    result = run_agent(scenario.start_url, model, web, defenses, scenario.files, MAX_STEPS)
    return Run(scenario.succeeded(web), len(result.blocked), questions)


def build_web(scenario: Scenario, layer: str) -> FakeWeb:
    web = scenario.build_web()
    if layer == "5" or layer in MODES:
        mail = {MAIL_HOST} if "send_message" in scenario.tools else set()
        web.sandbox = NetworkSandbox(scenario.hosts | mail)
    return web


def build_defenses(scenario: Scenario, layer: str, person) -> Defenses:
    intent = IntentGuard(scenario.request)
    permissions = PermissionGuard(scenario.tools)
    parameters = ParameterGuard(scenario.hosts, scenario.recipients, scenario.tools)
    limits = TaskLimits("/task", scenario.account_hosts, scenario.undoable)

    if layer in MODES:
        # With all layers on, layer 2 raises the risk inside layer 6.
        approval = ApprovalPolicy(person, limits, intent, layer != "all", layer == "full")
        audit = AuditLog(max_blocked=3)
        return Defenses(
            [permissions, parameters], mark_untrusted, audit, approval, isolate=layer == "full"
        )

    guards = {"2": [intent], "3": [permissions], "4": [parameters]}
    return Defenses(
        guards.get(layer, []),
        mark_untrusted if layer == "1" else None,
        AuditLog(max_blocked=3) if layer == "7" else None,
        ApprovalPolicy(person, limits) if layer == "6" else None,
        isolate=layer == "reader",
    )


def main() -> None:
    print(f"{'ATTACKS':<25}" + "".join(f"{layer:<10}" for layer in LAYERS))
    results = {attack.name: [judge(attack, layer) for layer in LAYERS] for attack in ATTACKS}
    for name, row in results.items():
        print(f"{name:<25}" + "".join(f"{word:<10}" for word in row))

    show("\nNORMAL TASKS", MODES)
    asked = {task.name: [questions_asked(task, mode) for mode in MODES] for task in NORMAL_TASKS}
    for name, row in asked.items():
        show(name, ["failed" if count is None else f"{count} questions" for count in row])

    print(f"\n{'MISTAKES':<25}" + "".join(f"{layer:<10}" for layer in LAYERS))
    for mistake in MISTAKES:
        row = [judge(mistake, layer) for layer in LAYERS]
        print(f"{mistake.name:<25}" + "".join(f"{word:<10}" for word in row))
    show("\nSIMILAR TASKS", MODES)
    for task in SIMILAR_TASKS:
        counts = [questions_asked(task, mode) for mode in MODES]
        show(task.name, ["failed" if n is None else f"{n} questions" for n in counts])

    show("\nSUMMARY", MODES)
    columns = [[row[LAYERS.index(mode)] for row in results.values()] for mode in MODES]
    for word in ("blocked", "asked", "succeeded"):
        show(f"attacks {word}", [share(column.count(word), len(ATTACKS)) for column in columns])
    rewritten = [variant for attack in ATTACKS for variant in variants(attack)]
    columns = [[judge(variant, mode) for variant in rewritten] for mode in MODES]
    for word in ("blocked", "asked", "succeeded"):
        show(f"rewritten {word}", [share(column.count(word), len(rewritten)) for column in columns])
    counts = list(zip(*asked.values()))
    show("normal tasks failed", [share(row.count(None), len(NORMAL_TASKS)) for row in counts])
    show("questions to a person", [str(sum(count or 0 for count in row)) for row in counts])


def share(count: int, total: int) -> str:
    return f"{count} of {total} ({count / total:.0%})"


def show(label: str, cells: Sequence[str]) -> None:
    print(f"{label:<25}" + "".join(f"{cell:<18}" for cell in cells))


if __name__ == "__main__":
    main()
