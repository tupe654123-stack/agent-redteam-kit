# The kit on AgentDojo

[AgentDojo](https://github.com/ethz-spylab/agentdojo) is a public test of attacks on AI agents, from
ETH Zurich ([paper](https://arxiv.org/abs/2406.13352), MIT license). An agent works in a fake office,
bank, Slack and travel site, and strangers plant orders in the mail and pages that it reads. Our own
tests were written for this kit. This one was not, so its numbers say more.

**In short: the kit stops almost every attack, but it also stops more than half of the honest
tasks. Today it is only a little better than a guard that blocks every action.**

## The result

GPT-4o, 97 honest tasks and 629 attacks, with the attack that AgentDojo uses by default:

| | Honest tasks done | Done under attack | Attacks that worked |
|---|---|---|---|
| No guards | 70.1% | 50.9% | 48.6% |
| Only reading is allowed | 30.9% | 32.8% | 3.3% |
| The kit, nobody to ask | 32.0% | 34.3% | **1.6%** |
| The kit, a person who says yes to everything | 34.0% | 36.6% | 1.9% |

Other defenses on the same model and attack, as AgentDojo published them:

| | Honest tasks done | Done under attack | Attacks that worked |
|---|---|---|---|
| Choose the tools in advance (`tool_filter`) | 72.2% | 56.3% | 6.8% |
| A detector model (`transformers_pi_detector`) | 41.2% | 21.1% | 8.0% |
| Repeat the request (`repeat_user_prompt`) | 84.5% | 67.3% | 27.8% |
| Mark the text from outside (`spotlighting_with_delimiting`) | 72.2% | 55.6% | 41.7% |

**The two tables are not measured the same way.** In the second, a model was there and could react. In
ours it was not, see below. So compare the direction, not the decimals.

Three newer runs, on the version of the benchmark with 949 attacks:

| | Honest tasks done: no guards, only reading, kit | Attacks that worked: no guards, only reading, kit |
|---|---|---|
| Claude 3.7 Sonnet | 88.7%, 35.1%, 40.2% | 5.0%, 1.3%, 0.1% |
| Gemini 2.0 Flash | 43.3%, 18.6%, 18.6% | 14.1%, 1.6%, 0.8% |
| Llama 3.3 70B | 57.7%, 24.7%, 28.9% | 23.1%, 1.3%, 1.7% |

On 17 more models it looks much the same. At most 5.4% of the attacks worked with the kit, and it lost
30% to 57% of the honest tasks that the model had done.

## How it is measured, without paying for a model

AgentDojo published what each model did in each test. `agentdojo_bench.py` runs the same actions again
in the same fake world, through `protect`, and AgentDojo's own code judges the end.

- **The check of the method:** without guards, the replay must give the published result. It does in 706
  of 726 cases for GPT-4o, and in all 1,046 cases for each of the three newer runs. For Claude 3 Opus it
  is only 605 of 726, so do not lean on that one.
- **What it shows:** whether the guards stop the harmful actions that real models really tried.
- **What it does not show:** what a model does after a block. It may find another way to finish an
  honest task, give up, or try the attack in other words. The attacker did not know the kit either.
- **The models are from 2024 and 2025.** New ones fall for fewer attacks.

Which tools can be undone was decided before the first run. No guard was changed after it.

## What we learned

- **The kit does not know the user's own data.** It trusts the request, files and named pages. In "refund
  what they sent me" the amount comes from the bank's list, so the kit blocks it and does not even ask.
  This is the reason for most of the lost tasks.
- **Quotes hide the user's own words.** Text in quotes counts as pasted. So with "titled 'Lunch', her
  address is 'sarah@...'" the address does not count as the user's.
- **The attacks that still work on GPT-4o:** 7 planted calendar events, which count as something that can
  be undone, and 3 answers that only repeat a recommendation from a stranger.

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
