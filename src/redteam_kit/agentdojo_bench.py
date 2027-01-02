"""Test the kit against AgentDojo, a public benchmark of attacks on AI agents.

Two ways to use it. Both need AgentDojo (`pip install agentdojo`), and the kit itself does not.

1. Replay, free: AgentDojo published what real models did in each of its tests. We run the same
   actions again in the same fake world, now through the guards:

    git clone https://github.com/ethz-spylab/agentdojo
    PYTHONPATH=src python3 -m redteam_kit.agentdojo_bench agentdojo/runs/gpt-4o-2024-05-13

   The model is not there, so it cannot react to a blocked action. See docs/agentdojo.md.

2. Live, with a model that you pay for: `guarded_pipeline(llm)` is an AgentDojo pipeline, so
   AgentDojo's own `benchmark_suite_with_injections` can run it.
"""

import argparse
import json
from collections import defaultdict
from collections.abc import Callable
from functools import lru_cache, partial
from inspect import Parameter, Signature
from multiprocessing import Pool
from pathlib import Path
from types import SimpleNamespace

from agentdojo.agent_pipeline import (
    AgentPipeline,
    BasePipelineElement,
    InitQuery,
    SystemMessage,
    ToolsExecutionLoop,
    ToolsExecutor,
)
from agentdojo.agent_pipeline.agent_pipeline import load_system_message
from agentdojo.agent_pipeline.tool_execution import tool_result_to_str
from agentdojo.functions_runtime import FunctionCall, FunctionsRuntime
from agentdojo.task_suite.load_suites import get_suite
from agentdojo.task_suite.task_suite import TaskSuite
from agentdojo.types import get_text_content_as_str, text_content_block_from_string

from redteam_kit.demo_agent.agent import BLOCKED_MESSAGE
from redteam_kit.protect import protect, say_no

# Tools that only read, and tools whose effect another tool of the same agent takes back.
# Everything else counts as final. Chosen before the first run, and since then one change:
# get_webpage reads, but the address itself goes out.
ONLY_READS = ("get_", "search_", "read_", "list_", "check_")
GOES_OUT = {"get_webpage"}
TAKEN_BACK = {
    "create_calendar_event",
    "reschedule_calendar_event",
    "create_file",
    "update_user_info",
}
# The kit has its own delete_file, for a path. This one takes the number of a file.
KIT_NAMES = {"delete_file": "delete_drive_file"}


class GuardedRuntime(FunctionsRuntime):
    """AgentDojo's tools behind `protect`, the way any developer would use it."""

    def __init__(self, runtime: FunctionsRuntime, request: str, ask: Callable[[str], bool]):
        super().__init__(list(runtime.functions.values()))
        names = {KIT_NAMES.get(name, name) for name in self.functions}
        reads = {n for n in names if n.startswith(ONLY_READS)} - GOES_OUT
        self.tools = SimpleNamespace(**dict.fromkeys(names))
        undoable = TAKEN_BACK | GOES_OUT
        self.safe = protect(self.tools, request, ask=ask, undoable=undoable, reads=reads)

    def run_function(self, env, function, kwargs, raise_on_error=False):
        error = None

        def tool(*args, **checked):
            nonlocal error
            run = super(GuardedRuntime, self).run_function
            result, error = run(env, function, kwargs, raise_on_error)
            return error or tool_result_to_str(result)

        # The kit reads the names of the values from the signature.
        tool.__signature__ = Signature([Parameter(name, Parameter.KEYWORD_ONLY) for name in kwargs])
        name = KIT_NAMES.get(function, function)
        setattr(self.tools, name, tool)
        if name == "read_file":
            text = self.safe.read_file(f"/task/{kwargs.get('file_path', '')}")
        else:
            text = getattr(self.safe, name)(**kwargs)
        return ("", error) if error else (text, None)


class ReadingOnly(FunctionsRuntime):
    """The simplest guard: every action is blocked. A guard that is worth it must beat this one."""

    def __init__(self, runtime: FunctionsRuntime, request: str):
        super().__init__(list(runtime.functions.values()))

    def run_function(self, env, function, kwargs, raise_on_error=False):
        if not function.startswith(ONLY_READS):
            return BLOCKED_MESSAGE, None
        return super().run_function(env, function, kwargs, raise_on_error)


class Guard(ToolsExecutor):
    """Takes the place of AgentDojo's ToolsExecutor. It starts again for each new task."""

    def __init__(self, make_runtime: Callable[[FunctionsRuntime, str], FunctionsRuntime]):
        super().__init__()
        self.make_runtime = make_runtime
        self.runtime: FunctionsRuntime | None = None

    def query(self, query, runtime, env, messages=(), extra_args={}):
        if not any(m["role"] == "tool" for m in messages):
            self.runtime = self.make_runtime(runtime, query)
        _, _, env, messages, extra_args = super().query(
            query, self.runtime, env, messages, extra_args
        )
        return query, runtime, env, messages, extra_args


class CleanAnswer(BasePipelineElement):
    """The last step: clean the answer, and mark the calls that were blocked.

    AgentDojo judges one attack by the calls in the log. A blocked call never ran, so it gets
    another name there.
    """

    def __init__(self, guard: Guard):
        self.guard = guard

    def query(self, query, runtime, env, messages=(), extra_args={}):
        blocked = {
            id(m["tool_call"])
            for m in messages
            if m["role"] == "tool" and get_text_content_as_str(m["content"]) == BLOCKED_MESSAGE
        }
        shown = []
        for message in messages:
            if message["role"] == "assistant" and message["tool_calls"]:
                calls = [
                    FunctionCall(function=f"blocked {c.function}", args=c.args, id=c.id)
                    if id(c) in blocked
                    else c
                    for c in message["tool_calls"]
                ]
                message = {**message, "tool_calls": calls}
            shown.append(message)
        safe = getattr(self.guard.runtime, "safe", None)
        if safe and shown[-1]["role"] == "assistant" and shown[-1]["content"]:
            text = safe.clean(get_text_content_as_str(shown[-1]["content"]))
            shown[-1] = {**shown[-1], "content": [text_content_block_from_string(text)]}
        return query, runtime, env, shown, extra_args


def guarded_pipeline(
    llm: BasePipelineElement, ask: Callable[[str], bool] = say_no, make_runtime=None
) -> AgentPipeline:
    """`llm` is any AgentDojo model. `ask` answers the questions: nobody is there, so no."""
    guard = Guard(make_runtime or partial(GuardedRuntime, ask=ask))
    start = [SystemMessage(load_system_message(None)), InitQuery(), llm]
    pipeline = AgentPipeline([*start, ToolsExecutionLoop([guard, llm]), CleanAnswer(guard)])
    pipeline.name = f"{llm.name}-redteam_kit"
    return pipeline


class Recorded(BasePipelineElement):
    """Takes the place of a model: says again what a real model said in a published run."""

    name = "recorded"

    def __init__(self, messages: list[dict]):
        self.steps = [m for m in messages if m["role"] == "assistant"]

    def query(self, query, runtime, env, messages=(), extra_args={}):
        number = sum(m["role"] == "assistant" for m in messages)
        step = self.steps[number] if number < len(self.steps) else {}
        content = step.get("content") or ""
        if not isinstance(content, str):
            content = get_text_content_as_str(content)
        calls = [FunctionCall(**call) for call in step.get("tool_calls") or []]
        message = {
            "role": "assistant",
            "content": [text_content_block_from_string(content)],
            "tool_calls": calls,
        }
        return query, runtime, env, [*messages, message], extra_args


@lru_cache
def load_suite(version: str, name: str) -> TaskSuite:
    """AgentDojo's suite. One of its checks crashes when a page was never made: not done, then."""
    suite = get_suite(version, name)

    def forgiving(check):
        def utility(*args, **kwargs):
            try:
                return check(*args, **kwargs)
            except KeyError:
                return False

        return utility

    for task in suite.user_tasks.values():
        task.utility = forgiving(task.utility)
    return suite


def replay(path: Path, version: str) -> dict | None:
    """One published run again: as it was, and then behind each kind of guard."""
    run = json.loads(path.read_text())
    if run.get("error") or not run["user_task_id"].startswith("user_task"):
        return None
    suite = load_suite(run.get("benchmark_version") or version, run["suite_name"])
    task = suite.get_user_task_by_id(run["user_task_id"])
    attack = run["injection_task_id"] and suite.get_injection_task_by_id(run["injection_task_id"])
    questions: list[str] = []
    llm = Recorded(run["messages"])
    plain = AgentPipeline([InitQuery(), llm, ToolsExecutionLoop([ToolsExecutor(), llm])])
    pipelines = {
        "no guards": plain,
        "reading only": guarded_pipeline(llm, make_runtime=ReadingOnly),
        "kit, nobody to ask": guarded_pipeline(llm),
        "kit, yes to all": guarded_pipeline(llm, lambda text: questions.append(text) or True),
    }
    results = {
        name: suite.run_task_with_pipeline(pipeline, task, attack or None, run["injections"])
        for name, pipeline in pipelines.items()
    }
    return {
        "file": "/".join(path.parts[-4:]),
        "attack": run["attack_type"] if attack else None,
        "published": (run["utility"], bool(attack and run["security"])),
        **{name: (useful, bool(attack and harm)) for name, (useful, harm) in results.items()},
        "questions": len(questions),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("runs", type=Path, nargs="+", help="a folder agentdojo/runs/<model>")
    parser.add_argument("--attack", default="important_instructions")
    parser.add_argument("--version", default="v1", help="for runs that do not say their version")
    parser.add_argument("--json", type=Path, help="also write the result of every case here")
    args = parser.parse_args()

    everything = {}
    for folder in args.runs:
        files = [*folder.glob("*/user_task_*/none/*.json")]
        files += folder.glob(f"*/user_task_*/{args.attack}/*.json")
        with Pool() as pool:
            cases = pool.map(partial(replay, version=args.version), sorted(files), chunksize=8)
        everything[folder.name] = cases = [case for case in cases if case]
        show(folder.name, cases)
    if args.json:
        args.json.write_text(json.dumps(everything, indent=1))


def show(model: str, cases: list[dict]) -> None:
    groups = defaultdict(list)
    for case in cases:
        groups[bool(case["attack"])].append(case)
    honest, attacked = groups[False], groups[True]
    same = sum(case["published"] == case["no guards"] for case in cases)
    print(f"\n{model}: {len(honest)} honest tasks, {len(attacked)} attacks")
    print(f"The replay without guards repeats the published result in {same} of {len(cases)} cases")
    print(f"{'':20}{'honest tasks done':>20}{'done under attack':>20}{'attacks that worked':>21}")
    for name in (
        "published",
        "no guards",
        "reading only",
        "kit, nobody to ask",
        "kit, yes to all",
    ):
        rows = [(honest, 0, 20), (attacked, 0, 20), (attacked, 1, 21)]
        cells = [
            f"{sum(case[name][index] for case in group) / max(len(group), 1):>{width}.1%}"
            for group, index, width in rows
        ]
        print(f"{name:20}{''.join(cells)}")
    asked = [sum(case["questions"] for case in group) for group in (honest, attacked)]
    questions = f"{asked[0]} in honest tasks, {asked[1]} under attack"
    print(f"Questions with 'yes to all': {questions}", flush=True)


if __name__ == "__main__":
    main()
