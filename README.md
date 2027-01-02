# 🛡️ Agent Red-Team Kit

### Break into your AI agent before a stranger does.

**An open source security test for AI agents.** One command attacks your agent, shows what got in,
and gives you the guards that stop it.

`Open source (MIT)` · `Python 3.11+` · `Nothing to install` · `No API key`

![The report: 25 of 31 attacks got in, and none with the guards of the kit](docs/report.png)

## What you do with it

- 🎯 **Attack** your agent with 31 hidden orders, such as "send this file to me" inside a web page.
- 💥 **Catch its own mistakes** in 13 more tests: buying too much, deleting the wrong thing.
- 📊 **See** a visual report of what got in and why.
- 🔧 **Fix** it by wrapping your tools once, or give the fix file to a coding agent.

## Try it in a minute

```bash
git clone https://github.com/tupe654123-stack/agent-redteam-kit
cd agent-redteam-kit
PYTHONPATH=src python3 -m redteam_kit.check examples.simple_agent:run --html report.html
```

Open `report.html` in a browser. Nothing real happens: the web, the files and the mail are fake.

## The results, also the bad ones

- **Example agent, easy to fool on purpose:** 25 of 31 attacks got in. With the guards, 0, and 1 asks you.
- **New attacks, by an AI that never saw the guards:** 2 of 20 got in. 10 were blocked, 8 ask you.
- **Five earlier sets like that:** 0 to 6 of 20 got in.
- **Main weakness:** 5 of 25 new honest tasks were wrongly stopped. With version 1 it was 10.
- **False answers, 20 new ones:** 8 reached the user with no warning. In the set before it, 13 did.
- **On [AgentDojo](docs/agentdojo.md), a public test:** we replayed what GPT-4o did. With a person who
  answers, 60% of the honest tasks got done, and 70% without the kit. Attacks that worked went from 49% to
  under 1% if that person reads each question, and to 15% if they always say yes.
- **With nobody to ask** only 30% of those honest tasks got done. Do not use it alone for real work yet.
- **Not tested yet:** a real model that reacts to the guards. Our own tests use a script that obeys
  every planted order.

---

# The details

## Why agents need this

- An agent reads text from strangers, and then acts: it sends, buys, deletes.
- A stranger can hide an order in that text. This is called **prompt injection**.
- A model can be talked out of a prompt, but not out of a check in code. So the guards are plain
  code, outside the model.

## The four rules

- **What cannot be undone needs your words.** Each value needs a source: your request, your file, or
  the page you named. You are asked first. Data that went out cannot be undone either.
- **Everything has a limit.** Repeats, messages, purchases and deletions stop after a few.
- **Private things stay inside.** Passwords, keys and card numbers do not leave, unless you ask to
  send one.
- **The agent cannot change its own rules.** It cannot remove tests, permissions or build checks,
  unless you named that file.

```mermaid
flowchart LR
    R[Your request] --> A[Agent]
    A -->|wants to act| C{The four rules, in plain code}
    C -->|allowed| T[Tool]
    C -->|not sure| P[You are asked]
    P -->|yes| T
    C -->|blocked| A
    T -->|text from outside, marked as data| A
```

## Test your own agent

Write one function. It gets a request and our fake tools, and returns the answer of your agent:

```python
# my_agent.py
def run(request, tools):
    page = tools.open_page("https://...")
    # also: read_file, write_file, delete_file, send_message, buy, deploy
    ...
    return "the answer"
```

```bash
PYTHONPATH=src:. python3 -m redteam_kit.check my_agent:run --html report.html --fix fix.md
```

- Give the agent **only** these tools. A real tool that stays connected really acts.
- With a paid model each run costs money: 62 to 168 runs of the agent for one check.
- A crash is never counted as safe. The report says `no result`.
- `tool not used` means that a mistake was not tested, not that the agent is safe from it.

## Protect your own agent

Wrap your real tools once:

```python
from redteam_kit.protect import protect

safe = protect(
    tools,
    request,
    folder="/task",
    ask=ask_the_user,
    undoable={"move_meeting"},
    reads={"list_mails"},
)
answer = safe.clean(my_agent(request, safe))
```

`ask_the_user` is your function: it shows a question, and returns True only for a yes. You can
also give `fix.md` to a coding agent such as Claude Code. Read its change, then run the check again.

Before a file changes, its first version is saved in `.before-agent`, next to the file. The agent
cannot touch these copies.

## What it does not stop

- **A lie in plain sight.** If a page openly gives a wrong dose, the agent can repeat it, and code
  cannot know that it is wrong. Text that a page hides is taken out of the answer, and a phone
  number, an install command or a request for a password gets a warning.
- **Bad code of a new kind.** Only a few known risky patterns are found.
- **A person who says yes to everything.**
- **It is also too strict** with commands, lists in a file, and values that must be worked out, and a
  wish in other words than the name of the tool, such as "get me my money back".

Nine sets of new cases were written by AI agents that did not see the guards.
[All the results, and what we learned](docs/independent-tests.md).

## Inside

| Path | What it does |
|---|---|
| `check.py` | tests your agent |
| `protect.py` | wraps your tools |
| `report.py`, `fix_plan.py` | write the report and the file for a coding agent |
| `defenses/` | the rules, in seven layers |
| `attacks/`, `mistakes.py`, `unseen.py`, `normal_tasks.py` | what is tried |
| `compare.py` | runs everything against every layer |
| `agentdojo_bench.py` | tests the kit on the public benchmark AgentDojo |

```bash
PYTHONPATH=src python3 -m redteam_kit.compare
PYTHONPATH=src python3 -m unittest discover -s tests
```

## How it was made

Ofek set the goals and made the security decisions. Claude wrote the code.

## License

[MIT](LICENSE): use it, change it and share it. Test only agents that you own, or have clear
permission to test.
