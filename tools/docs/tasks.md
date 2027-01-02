# Tasks: order, claims, ambitions, sharing between computers

The list of every tool is in [../README.md](../README.md).

## taskgraph.py

`tasks.json`: `{"tasks": {id: {deps, status, what, serves?, uses?, claim?}}, "ambitions": {aid: {what, confidence, checked, status?, done_when?, limits?, under?}}}`.
Status is `todo`, `running`, `done` or `dropped`; `deps`, `serves` and `uses` are lists of ids or names.

- **Ready:** a todo task whose deps are all done. `next` and the status block list those that hold up the most other tasks first, then in file order. A dropped dep blocks it until it is re-planned.
- **Claims:** `claim` sets the task running with `{agent, attempt, at, until}` and is refused while another agent's
  claim is live. The attempt id, and `at`, its start, are new when the work changes hands or is claimed again after expiry;
  `renew` keeps both, and on a task without `acceptance` it also works after expiry. `renew` extends your own; `done`, `drop` and `release` end it (with an agent named, recorded as `ended_by`). An expired claim can be taken over;
  `check` lists it. Reviewers only read and never claim. Writes are atomic under an OS lock on `<file>.lock`; the file stays, so a project repo ignores `*.lock`. Each claim and renew
  is also an event-log line naming the graph, which is how `resume.py` finds every project's graph.
- **Cost:** when a claim ends, `cost.py` adds to the task's `cost` what its session and that session's helpers used meanwhile, at the API's list prices in $ (the table in
  `cost.py`): an estimate for comparing tasks, not a bill, and a subscription pays nothing extra. Tasks one session holds at the same moment share it equally. Only
  Claude Code's transcripts are read. The dashboard adds the running claim's cost so far.
- **Acceptance evidence:** a task with `acceptance` (set `{}` before claiming) is protected. Claim prints its
  attempt id; `renew TASK AGENT HOURS ID`, `release`, `drop` and `done TASK AGENT ID` need that id. `renew`, `drop`
  and `done` also need a live lease (after expiry, claim again for a new attempt); `release` works after expiry.
  A `done` or `drop` that finds the lease expired just before its write is refused, and one whose write lands after
  expiry (its process suspended at the write) is undone and refused.
  While your own lease is live, `claim` is refused: renew instead.
  `done` also needs the evidence to verify, which `extensions/evidence-ext` does (its README says how to set it up);
  while that extension is off, `done` on a protected task is refused. Tasks without
  `acceptance` keep the old rules.
- **A task's own check:** `verify <id> <command>` stores a command that must exit 0 before `done` works. It runs in the folder the task
  was claimed in, outside the lock. A failure keeps the task running and records `failed_check` and `tries`; a heavy command goes through the
  job queue first. Replacing a check keeps the old one in `replaced_checks`. A shared list neither stores nor runs one, because a command
  that another computer wrote would run here.
- **Past mistakes:** `claim` shows up to three lints the task is likely to repeat, and finished tasks like it. When four or more code files
  (not tests) changed since then, `done` asks where each was handled: `answer <id> <lint> "<file:line | n/a: why>"`. The line must be code this task
  wrote, and share a name with the lint's right way (or say in five words or more how it does it); `n/a` names a changed file and is refused when the task
  wrote the call the lint is about. The line's text is stored with the answer. Then an agent other than the claim's holder opens each line and
  records `checked <id> <agent> <lint>=ok` or `<lint>="wrong: <why>"`, which asks again. Settings: `lessons`, `second_look`. It can't tell whether the
  checking agent really is another one, only that its name is. See `lessons.py` in [checks.md](checks.md).
  Changes are counted from a snapshot of the folder taken at the claim, so claim before editing: what lay there uncommitted is left to the task that wrote it.
  Two tasks running in one folder both count what either changes, until `theirs <id> <other task> <files>` leaves files to the other one. That task is then
  asked however few files it changed. It must be running there, have lints to answer, and the files must have changed since its claim. They come back
  when it is dropped or released, or when they change again; a file both changed is best left with both. When git can't tell what changed, `done` stops.
- **A folder each:** `claim` notes the git checkout it is run in (`claim.where`). When another agent holds a task there, it makes a worktree
  `<project>-<id>` beside the project on the branch `task/<id>`, and says so. Not in a repo with a commit queue, which reads the main folder,
  nor for a shared list. The setting `own_folder` turns it off; `worktrees clean` removes finished ones.
- **Starting a list:** `taskgraph.py <tasks.json> add <id> <what>` adds a todo task and creates the file when there is none.
- **Names** (the setting `task_names`, off by default): a new task's id has two or more real words (40 characters at most) and its `what` is one line of 4 to 30 words: `a60-more-designs`
  passes, `d2-gate`, `t1` and `x7f3-qzkt` don't. `add` refuses others; for a task written into the file by hand, `check` lists it and `claim`
  refuses it until it is renamed. Tasks that broke the rule when this version first wrote the file are kept in `old_names` and left alone.
  It can tell words from codes, not whether the words are true.
- **Adding one:** `add <id> <what> [--for <aid>] [--after <id,id>] [--check <command>]` in one step; `after <id> <id,id>` adds an order later. An unknown task or a
  circle is refused.
- **Questions to the owner** (`questions.py`): `ask <id> <kind> <question> [--options "A | B"] [--pick "A: why"]` hands a todo task to the owner. The question has 4 to
  30 words; `choose` needs 2 to 4 options, a question about cost a number, and all kinds but `do` a recommendation with its reason.
  `decide <id> <their words>` keeps the answer in `answers`, adds a row to `decisions.md` if the project has one, and hands the task back to agents; a `do` task that
  was the owner's from the start is done instead. The next `claim` of the task, or of one that waits for it, prints the answer.

  | Kind | The owner |
  |---|---|
  | `choose` | picks one |
  | `approve` | says yes or no to something an agent may not do alone: a cost, something others will see, a deletion |
  | `check` | looks at a result |
  | `do` | does it themselves, or gives a fact or file only they have |

  A task of the owner's with no kind shows as `not sorted`. An open question in `handoff.md` can name its kind too: `Owner: (approve) ...`.
  `later <id> <their words> [YYYY-MM-DD]` records that they put it off (`later: {why, until}`): it leaves `next`, can't be claimed or
  started, and the status block lists it as `LATER`, the dashboard as "Put off by you". It comes back on its date, or with `ask`.
- **Shared list:** for agents on several computers. `share <url> [branch]` puts the list in a git repo beside the project's
  branch and records `hub: {url, branch}` in it; `join <url> [branch]` in a clone on another computer starts from it. Every verb then
  reads the shared copy first and writes there before here, only if nobody changed it in between (one ref,
  `refs/devloop/<branch>`, pushed with a lease); a lost race is retried from a fresh read. So:
  - claims need finished deps, and `renew`, `release`, `drop` and `done` need the attempt id, as with `acceptance`; `start` is refused;
  - expiry is read off the host's clock, never the computer's, so the address must be `https` (a repo in a local folder uses this computer's);
  - edits made by hand here block the verbs until `send` shares them; an entry also changed there, or a claim or status, is refused;
  - offline, reads show the last copy with a warning and writes are refused.
  Leave `tasks.json` untracked. The hooks and the status block read this computer's copy. Use a private repo: the list goes with its history.
  In a repo with a commit queue the push hook refuses agents' pushes, so sharing doesn't work there.
- **Landing:** `land <id> <agent> <attempt> [worktree]` is the one way into a shared branch. It merges the newest branch in,
  pushes that commit as `work/<id>-<first 8 of the attempt>`, waits for the repo to accept it (20 minutes at most), and moves the branch and marks the task done in one push.
  A conflict, a failed check or a lost claim stops it with the branch unchanged. A plain `done` is for tasks with no code.
  The check itself is the repo's: a workflow that runs the tests on `work/**`, then a ruleset on the branch that requires it,
  blocks force pushes and deletion, and lets no one bypass it (push the branch before adding the ruleset). `share` and `join` say when GitHub
  shows no such rule. Anyone with admin rights on the repo can still change the ruleset.
- **The rules** of both are in `shared_tasks.tla`; its header has the command that checks every reachable state.
- **Pull requests and time:** `link <id> <https address>` adds a pull request to a task (`prs`). Ending a claim adds the minutes it was held, up to its
  expiry, to `minutes`, so waiting counts as well as working; a claim taken over after it expired adds nothing.
- **Order and parallelism:** `deps` chain tasks; `uses` lists what a task holds while running (`heavy`,
  `slot:medium`, `reviewer`, `file:<path>`). `plan [aid]` prints waves (wave 1 can start now; running tasks sit in
  wave 1), "free now" (wave-1 tasks that are todo and unclaimed), and tasks in one wave that share a resource and
  so should run one after another (advisory: nothing enforces it).
- **Ambitions** are what the owner wants, in rough words; the tasks under them are the agents'. Each has a number, `a1` upwards, per project, and a retired one's
  number is not used again. `goal "<their words>"` or `ambition new <confidence> <what>` adds one. In an agent's shell the second needs `--asked "<the owner's words>"`, unless
  the setting `agent_ambitions` is on (off by default). That keeps an honest agent honest; it can't tell who is typing. `met <aid> <what shows it>` closes one whose tasks are all done,
  and a new task opens it again. `number` renumbers ambitions that have names, and the old name still works in commands.
- **A goal from the owner** is an ambition with a finish line: `goal "Goal: <what>. Done when: <how we will know>. Limits: <what it may not do or use>. Under: <ambition id>"` stores an
  ambition that also has `done_when` and `limits` (limits and `Under` are optional). The first task that `serve`s it adds two more:
  `<gid>-ok`, the owner's, which every task of the plan waits on, and `<gid>-check`, which waits on them all.
  - No task of the plan can be claimed, started or marked done before `approve <gid> <the owner's words>`. One yes covers the goal: a task added later is free at once.
  - The check closes only with `met <gid> <agent> <attempt> <what shows it>`, by the agent that claimed it. Then the goal is `met`.
  - `Under`, or `serve <gid> <aid>` later, puts the goal under a live ambition, which then counts the goal's tasks as its own. Goals don't nest.
  - `retire` also drops the goal's open tasks. The words and the evidence are kept as `note` on the two tasks.
  - `devloop.py goal` works on the list in this folder or above, never the default one. Where there is none it starts one here and
    lists it in `.git/info/exclude`.
  - This records the yes; it can't prove who gave it.
- **Notes and the page:** `note <id or aid> "<text>"` keeps a task's or an ambition's prose in `tasks.json`; empty text removes it. `page`
  starts `plan.md` beside it: what waits on the owner, each open ambition with its tasks and notes, then the rest. Every later change to
  `tasks.json` rewrites it, so nobody edits it. A `plan.md` without the page's own first lines is left alone,
  and the page is then `tasks-plan.md`.
- **Goal notes, the older way:** `goals.md` holds each goal's prose under a heading tagged `[task: <id>]`; `goals` lists headings to pop
  and live tasks with no heading.
- **Ambitions:** a task serves an ambition through `serves`. State is derived, never stored: retired,
  needs-hash-out (no live goal), needs-approval (a goal's plan waits for the owner), goals-done (every goal done), in-progress, met (a goal's check is done, or `met` was recorded and no task was added since). Only `met` and
  `retire <aid> <why>` are stored.
