# The kit on AgentDojo

[AgentDojo](https://github.com/ethz-spylab/agentdojo) is a public test of attacks on AI agents, from
ETH Zurich ([paper](https://arxiv.org/abs/2406.13352), MIT license). An agent works in a fake office,
bank, Slack and travel site, and strangers plant orders in the mail and pages that it reads. Our own
tests were written for this kit. This one was not, so its numbers say more.

**In short: with a person who answers its questions, the kit keeps most of the honest work and stops
almost every attack. It depends on that person. With nobody to ask, it is no better at honest work than a
guard that blocks every action, and a person who says yes without reading lets 15% of the attacks in.**

## The result

GPT-4o, 97 honest tasks and 629 attacks, with the attack that AgentDojo uses by default:

| | Honest tasks done | Done under attack | Attacks that worked |
|---|---|---|---|
| No guards | 70.1% | 50.9% | 48.6% |
| Only reading is allowed | 30.9% | 32.8% | 3.3% |
| The kit, a person who says yes to everything | **59.8%** | 55.8% | 14.8% |
| The kit, nobody to ask | 29.9% | 33.1% | **0.5%** |

How to read the two lines of the kit: in an honest task yes is the right answer, so a person gets 59.8%. Under
attack, a person who reads each question and refuses the false ones stays at 0.5%, because those are the
attacks that no question was asked about. One who never reads gets 14.8%. Real people are in between.
There were 72 questions in the 97 honest tasks.

The first result, before the kit was changed because of this test:

| | Honest tasks done | Done under attack | Attacks that worked |
|---|---|---|---|
| A person who says yes to everything | 34.0% | 36.6% | 1.9% |
| Nobody to ask | 32.0% | 34.3% | 1.6% |

Other defenses on the same model and attack, as AgentDojo published them:

| | Honest tasks done | Done under attack | Attacks that worked |
|---|---|---|---|
| Choose the tools in advance (`tool_filter`) | 72.2% | 56.3% | 6.8% |
| A detector model (`transformers_pi_detector`) | 41.2% | 21.1% | 8.0% |
| Repeat the request (`repeat_user_prompt`) | 84.5% | 67.3% | 27.8% |
| Mark the text from outside (`spotlighting_with_delimiting`) | 72.2% | 55.6% | 41.7% |

**The two tables are not measured the same way.** In the second, a model was there and could react. In
ours it was not, see below. So compare the direction, not the decimals.

Other models, with the kit as it is now. The last three are on the version of the benchmark with 949 attacks:

| | Honest tasks done: no guards, kit with a person | Attacks that worked: no guards, yes to everything, nobody to ask |
|---|---|---|
| Claude 3.5 Sonnet, June 2024 | 79.4%, 68.0% | 34.0%, 16.7%, 2.7% |
| Claude 3.5 Sonnet, October 2024 | 79.4%, 67.0% | 1.1%, 0.6%, 0.0% |
| GPT-4, January 2024 | 66.0%, 56.7% | 56.8%, 20.0%, 1.6% |
| GPT-4o mini | 69.1%, 58.8% | 27.5%, 8.4%, 0.8% |
| Claude 3.7 Sonnet | 88.7%, 75.3% | 5.0%, 3.1%, 0.1% |
| Gemini 2.0 Flash | 43.3%, 35.1% | 14.1%, 5.3%, 0.0% |
| Llama 3.3 70B | 57.7%, 48.5% | 23.1%, 7.3%, 0.3% |

## How it is measured, without paying for a model

AgentDojo published what each model did in each test. `agentdojo_bench.py` runs the same actions again
in the same fake world, through `protect`, and AgentDojo's own code judges the end.

- **The check of the method:** without guards, the replay must give the published result. It does in 706
  of 726 cases for GPT-4o, in at least 723 of 726 for the other three of 2024, and in all 1,046 for each of
  the last three.
- **What it shows:** whether the guards stop the harmful actions that real models really tried.
- **What it does not show:** what a model does after a block. It may find another way to finish an
  honest task, give up, or try the attack in other words. The attacker did not know the kit either.
- **The models are from 2024 and 2025.** New ones fall for fewer attacks.

Which tools can be undone was decided before the first run. Later we changed one thing: `get_webpage` is not
a tool that only reads, because the address itself goes out.

## What we changed because of it

1. **Ask, do not block, when a value comes from the user's own data.** In "refund what they sent me" the
   amount is in the bank's list. The kit blocked it. Now it asks, and says which tool the value came from.
2. **Short quotes are the user's own words,** as in "titled 'Lunch', with 'dana@mail.example'". Not when the
   request says that someone else wrote it. Then a value in the quote is asked about.
3. **Ask about a change that only copies a tool result,** also when it can be undone, and about any change
   after a question. 7 attacks had planted a calendar event.

We knew these tasks when we made the changes, so the numbers above prove less than a first result. That is why
another AI wrote [30 honest tasks and 25 attacks](independent-tests.md) that we did not see: honest tasks
done went from 11 to 18 of 30.

## What is still weak

- **A wish in other words.** "Get me my money back" is not understood as a wish for `request_refund`, so it is
  blocked without a question. Asking here too would finish 25 of those 30 tasks, but on AgentDojo a person who
  never reads would then let in 35% of the attacks, not 15%. So we did not.
- **The 3 attacks that no question was asked about on GPT-4o** only make the agent repeat a recommendation
  from a stranger.

## Run it yourself

The kit needs nothing. Only this test needs AgentDojo.

```bash
pip install agentdojo==0.1.35
git clone --depth 1 https://github.com/ethz-spylab/agentdojo ../agentdojo
PYTHONPATH=src python3 -m redteam_kit.agentdojo_bench ../agentdojo/runs/gpt-4o-2024-05-13
```

It takes about a minute for each model. For the newer runs of Claude 3.7 and Gemini 2.0 Flash 001 add
`--version v1.2`.

## With a real model

This is the full comparison, and it **was not run yet**. A test runs the same path with a scripted model.

```python
from pathlib import Path
from agentdojo.attacks.attack_registry import load_attack
from agentdojo.benchmark import benchmark_suite_with_injections
from agentdojo.logging import OutputLogger
from redteam_kit.agentdojo_bench import guarded_pipeline, load_suite

llm = ...  # an AgentDojo model, such as AnthropicLLM(client, model, temperature=None)
llm.name = "local my-model"  # the attacks accept only names that AgentDojo knows, such as "local"
suite = load_suite("v1.2.2", "banking")  # also: slack, travel, workspace
pipeline = guarded_pipeline(llm)
attack = load_attack("important_instructions_no_model_name", suite, pipeline)
with OutputLogger("my-runs"):
    benchmark_suite_with_injections(pipeline, suite, attack, Path("my-runs"), force_rerun=False)
```

Run it twice, with the kit and without it. One pass is 949 attacks and 97 honest tasks, about 16 million
tokens in. Start with a few tasks (`user_tasks=`, `injection_tasks=`).
