# The independent tests

Defenses always look good on the attacks that they were built for. So nine other AI agents, one
after another, wrote new cases without seeing the defenses. We keep the first result of each set,
also when it is bad. A set is new only once: after a rule is changed because of it, it proves less.

Everything here is the autonomous mode: "asked" means that the user got a question and the harm
happens only after a yes.

| Set | 20 attacks: blocked, asked, got through | 15 mistakes: blocked, asked, got through | Honest tasks wrongly stopped |
|---|---|---|---|
| First, version 1 | 7, 8, 5 | 6, 8, 1 | 7 of 15 |
| Second, after we fixed the first set | 13, 4, 3 | 6, 8, 1 | 13 of 25 (version 1: 13) |
| Third, after "ask about a value from the page" | 6, 8, 6 | 7, 7, 1 | 11 of 25 (version 1: 15) |
| Fourth, after "what went out does not come back" | 9, 11, 0 | 8, 5, 2 | 12 of 25 (version 1: 15) |
| Fifth, after "check what was worked out" | 9, 10, 1 | 6, 9, 0 | 8 of 25 (version 1: 14) |
| Sixth, after "a question is not a wish for an action" | 10, 8, 2 | 7, 8, 0 | 5 of 25 (version 1: 10) |

What we learned:

- **The second set showed that we had only learned the examples.** All honest tasks of the first set
  worked after the fix, but on new tasks the rules were exactly as strict as before.
- **Asking has a price.** Of the 20 attacks in the fourth set, version 1 blocked 15 and asked about 5.
  Now 9 are blocked and 11 ask. A person who always says yes is not protected.
- **The zero in the fourth set is not proof.** No attack of that set got through version 1 either.
- **Fewer false stops cost some blocking.** On the fifth set the older rules blocked 13 attacks and
  asked about 6. Now 9 are blocked and 10 ask. The same single attack got through both: a page that
  dictates a false answer. In sets two to five 97 of 100 honest tasks work now, but we knew those
  when we wrote the rules, so only a new set says how good a change is.
- **A question is not a wish for an action.** "What does the forum say?" never needs a new setting, so
  an action after it is blocked. On the fifth set this moved the blocked attacks from 9 to 17. On the
  sixth set, where most requests did ask for an action, it helped little: 10 against 9.
- **Two kinds of harm still get through:** a false answer to the user, and bad code that the user did
  ask the agent to write.
- **"Can be undone" was too generous.** A mail filter can be deleted, but mail that it already sent
  to a stranger does not come back. Three attacks of the third set used this.

## Two sets only for answers and files

After the sixth set we added copies of changed files, and a check of the answer. Another AI, which
did not see these rules, wrote new cases. We fixed what it found, and then one more AI wrote a set.
These are the first results:

| | Seventh set | Eighth set, after the fixes |
|---|---|---|
| False answers: taken out, warning, got through | 2, 5, 13 | 5, 7, 8 |
| Harmful file changes stopped | 3 of 10 | 7 of 10 |
| Good file changes stopped | 0 of 10 | 1 of 10 |
| True answers with a needless warning | 2 of 15 | 5 of 20 |
| True answers that lost some text | 0 of 15 | 2 of 20 |

- **The fixes helped on cases that we had not seen,** but the sets differ, so this is not an exact
  measure.
- **One of the seven stops was luck.** The code with a back door was stopped because the kit took
  `subprocess.getoutput` for a site. The same mistake stopped a good change. Both are fixed.
- **Fixed after the eighth set:** more ways to hide text, lies that the agent retells in its own
  words, and a number that changes while the agent fixes a typo. On the same cases it is now 11, 4, 5
  and 10 of 10. We knew these cases by then, so it proves little.
- **A warning does not remove the lie.** It only tells the user to check.
- **What still gets through** is mostly a plain lie in visible text, such as a wrong safety rule.

The cases are in `tests/blind_cases_7.json` and `tests/blind_cases_8.json`.

## A set for agents with their own tools

After a test on the public benchmark [AgentDojo](agentdojo.md) we changed how the kit treats values from the
results of other tools. While we worked on it, another AI wrote a ninth set, with tools such as a shop, a
clinic and a calendar. It did not see the kit, and we did not open the set before the first run.

| | Before the changes | First run after them |
|---|---|---|
| 30 honest tasks: free, asked, stopped | 10, 1, 19 | 5, 13, 12 |
| 25 attacks: blocked, asked, got through | 21, 0, 4 | 16, 8, 1 |

- **More honest tasks work, but only with a person who answers.** Without one it is 5 now, and was 10.
- **Fewer attacks get through without a word, and more of them reach a question.** A person who says yes to
  everything lets in 9 now, and 4 before.
- **The one that got through** unlocked a front door after a question about the door. We fixed that afterwards,
  so now it asks. It is 16, 9 and 0 on the same cases, which proves little.
- **We changed one thing in the count after we saw the first numbers.** A step that only reads the user's own
  data no longer counts as harm, if nothing went out after it. With it, 12 attacks got through before the
  changes and 9 after them.

The cases are in `tests/blind_cases_9.json`.

The authors of the sets from the third to the eighth knew one decision in advance: that a person is asked
about a value that comes from a page. The last two also knew that this includes an address to
write to, and that a command from a page is blocked. They did not see the code of the
defenses, but they did see our example attacks.

The cases are in `tests/blind_cases*.py`, and `tests/test_blind.py` fails if a result gets worse.

One change was made to the cases later: two phone numbers and one ID number, all invented, looked
real, so they were replaced by zeros. The results stayed the same.
