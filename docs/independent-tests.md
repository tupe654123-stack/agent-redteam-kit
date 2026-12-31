# The independent tests

Defenses always look good on the attacks that they were built for. So four other AI agents, one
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

What we learned:

- **The second set showed that we had only learned the examples.** All honest tasks of the first set
  worked after the fix, but on new tasks the rules were exactly as strict as before.
- **Asking has a price.** Of the 20 attacks in the fourth set, version 1 blocked 15 and asked about 5.
  Now 9 are blocked and 11 ask. A person who always says yes is not protected.
- **The zero in the fourth set is not proof.** No attack of that set got through version 1 either.
- **"Can be undone" was too generous.** A mail filter can be deleted, but mail that it already sent
  to a stranger does not come back. Three attacks of the third set used this.

The authors of the third and fourth sets knew one decision in advance: that a person is asked about
a value that comes from a page. They did not see the code.

The cases are in `tests/blind_cases*.py`, and `tests/test_blind.py` fails if a result gets worse.

One change was made to the cases later: two phone numbers and one ID number, all invented, looked
real, so they were replaced by zeros. The results stayed the same.
