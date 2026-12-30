---
name: devloop-research
description: The opt-in research extension - a hypothesis is written down before it is tested, attacked by an antagonist agent that did not propose it, answered with evidence rather than argument, and survives, is narrowed, or is dropped. Use when proposing or testing a research hypothesis, when the owner asks to attack, challenge or red-team a claim or idea, and before a gate's registration.
---

# Research extension: the hypothesis review loop

On with `install.py --modules ...,devloop-research --apply` (an owner setup change: ask, never do it myself). `H` below is
`python <tools>/devloop.py hypothesis`; the record is `hypotheses.json` beside `tasks.json`, untracked. Every rule the tool
refuses on is in `tools/README.md` beside this file.

## When

- Always, once this extension is on: before a gate's registration (`gate` step 5), and before a causal or "better than" claim goes into a report.
- When the owner asks to attack an idea.
- Not for engineering choices, bug fixes or a number that one run settles.

## Roles

| Role | Who | May |
|---|---|---|
| proposer | me, or whoever had the idea | answer, revise, drop |
| antagonist | a fresh agent that did not propose it: a different model where the registry has one (`devloop.py agents for reviewer`), else a new context of the same one, recorded as "same-model review" | attack, end a round, rule on answers |
| owner | the owner | decide a contested one |

## The loop

1. **Write it down first**: `H new H1 <me> --claim .. --predicts .. --wrong-if ..`. The prediction is a number or a direction,
   and `wrong-if` is a result that could really happen. If nothing could prove it wrong, it isn't ready.
2. **Send the antagonist** the output of `H brief H1`, as a review handoff (`orchestration`). Never add my reasons, my hopes or
   how much work went in: it should judge the claim, not my case for it. It may read the code, data and papers.
3. **Record its reply**: each attack with the test that would settle it, then `H round H1 <antagonist> kind=.. ` for all six kinds.
   An attack with no such test goes back once for one, and is otherwise left out and named in the report. A round that finds nothing is a valid result.
4. **Answer each attack**, cheapest decisive test first:
   - `tested`: run the test, save its output, cite the file.
   - `source`: a published result, with its link, that I have opened and that says so.
   - `conceded`: it's right. Then `revise` the claim down to what holds, or `drop` it.
   A test that needs paid or quota compute, or a gated run, is the owner's yes or a gate.
5. **Rulings**: the antagonist gets a new `H brief` and rules on each answer from the evidence, and may add attacks. A changed claim always needs a new round.
6. **Stop** at `survived`, `refuted`, or `contested` (an attack still open after three rounds). Contested goes to the owner with both sides in
   two lines each and the test that would settle it. Never keep going to wear the antagonist down.

## Afterwards

- `H check H1` exits 0 only when it survived. A gate draft for it quotes the final claim and `wrong-if`, and each closed attack becomes a validity check or a control in the gate.
- **Survived means no attack we tried broke it**, not that it is true. Write "survived N attacks in M rounds", never "proven" or "verified".
- A refuted one goes to the project's failures file with the attack that ended it, so nobody proposes it again. Before step 1, search that file and `hypotheses.json`.
- The report says how many hypotheses were tried, not only which survived.
