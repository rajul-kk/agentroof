# commitq.py

`commitq.py add <folder> "<message>" <path | rm:path>...` stores the files as they are now and appends a commit to
`<commit_schedule>/<folder>/plan.json` (`.` is the `commit_schedule` folder itself). `commitq.py run` is the timer: one process for
every folder, started by `add` when none runs. Later edits to a queued file never reach that commit. Dates are real.

Make a folder and its plan by hand once per repo:

| Key in `plan.json` | Meaning |
|---|---|
| `repo` | the repo's folder |
| `gap_min` | `[lo, hi]` minutes between commits, picked at random; without it the timer leaves the folder alone |
| `quiet_hours` | `[start, end]` in local hours with no commit or push (default `[1, 9]`; equal numbers: none) |
| `push` | `[[local branch, remote branch], ...]`, sent to `origin` as fast-forwards; leave it out to push nothing |
| `push_every` | `[lo, hi]` commits per push (default `[1, 2]`); an empty queue pushes what is left |
| `push_gap_h` | `[lo, hi]` hours between pushes, in place of `push_every` |
| `commits` | the queue; start with `[]` |

`state.json` beside it holds the next commit and when it is due. Stop the timer by deleting `TIMER_RUNNING`. `watches.json` may hold
`{"id", "check", "then", "cwd", "log", "every_s"}` entries: `check` runs every `every_s` seconds, and when it exits 0 `then` starts, once.

Each folder logs to `commit.log`, and to the shared event log as `timer:<folder>` with one of these events: `owned`, `committed`,
`commit-failed`, `commit-due`, `pushed`, `push-failed`, `push-held`, `push-due`, `push-retry`. The timer itself logs `start`,
`stopped`, `error`, `watch-started`, `watches-unreadable`. `committed` names the task its session held when it was queued.
