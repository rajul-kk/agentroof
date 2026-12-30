# Research extension tools

On only where the machine installed `devloop-research`; run through `devloop.py hypothesis`.

`hypotheses.py` keeps `hypotheses.json` beside the nearest `tasks.json` (else in the current folder; `--file` names another).
Keep it out of git with `.git/info/exclude`.

| State | When |
|---|---|
| `not attacked` | no finished round |
| `under attack` | an attack is open |
| `changed since the last attack round` | the claim, prediction or `wrong-if` was revised after the last round |
| `contested` | an attack is still open three rounds after it was raised, counting its own: the owner decides |
| `survived`, `survived, narrowed` | a finished round on the current version and every attack closed; narrowed if it was ever revised |
| `refuted` | dropped by its proposer; final |

What it refuses:

- an attack, a round or a ruling by the proposer, and an answer, a revision or a drop by anyone else;
- an attack without a test that would settle it, and a round that leaves out one of the six kinds;
- a `tested` or `source` answer with no evidence file or link;
- closing an attack that has no answer, or a conceded one before the hypothesis changed.

An answer pins its evidence file by sha256, so the attack opens again if the file changes or goes; a conceded
attack stays closed, because the changed claim closed it. A link is not opened or
checked: the antagonist does that. Agent names are taken on trust: this catches honest mistakes, not one agent playing both roles.
