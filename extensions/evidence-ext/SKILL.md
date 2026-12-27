---
name: evidence-ext
description: The opt-in evidence extension - tasks that may only be marked done with pinned proof (a numeric claim's manifest or a build report, checked for the current attempt), and the quality comparison of a commit with the working tree. Use only when a task in tasks.json has `acceptance`, when the owner asks for a task to need proof before done, or for a `devloop.py quality` run.
---

# Evidence extension

Turned on for the machine with `install.py --modules ...,evidence-ext --apply` (an owner setup change: ask, never do it myself).
While it is off, a task with `acceptance` can be claimed and worked on, but `done` is refused.

1. Before the claim, the task gets `"acceptance": {}`. Claim it and keep the attempt id it prints.
2. Do the work. For a number: write the manifest with its result, tests and review records. For a code change: `devloop.py
   quality REPO REF PROFILE OUTPUT --task TASK --attempt ID`.
3. A reviewer who did not do the work checks it and sets the pin in `acceptance`. I never set my own pin.
4. `done TASK AGENT ID`. Anything but `valid` (`stale`, `unknown`, `failed`, `unsupported`) is refused: fix the evidence or redo
   the work, never remove `acceptance` to get past it.

The formats and every state are in `tools/README.md` beside this file.
