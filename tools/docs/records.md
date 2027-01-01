# Records and tidying: what happened, what was learned, and clearing up

The list of every tool is in [../README.md](../README.md).

## eventlog.py

One JSON line per event in `EVENTLOG` (or the config's `events_log`): `t` (local time), `job`, `event`, plus
details (`emit("g92e", "start", pid=1234)`). `state()` gives each job's last event in the current file, so after a
crash or reboot one call shows what ran and how it ended. Reads only the last 1 MB; appends take a lock (`<name>.append.lock`), since two at once would overwrite each other on Windows; before one, a file over
5 MB is rotated to `<name>.1.jsonl`, so `state()` no longer sees jobs whose last event was before the rotation.
`wait <target>...` polls every 30 s (for up to 12 h, `--timeout-min`) until each target's last event ends it,
and prints them. A target is a job name (its last event is `end`, `run-end`, `recorded`, `downloaded` or `failed`),
`run:<id>` (one `launch.py` run; another launch of the same job name never wakes it; if its worker has been gone for a
minute, killed or lost to a restart, `wait` itself logs `end rc=lost`) or `task:<id>` (a task-graph
task marked done or dropped, in any graph). `--since <local ISO time>` ignores earlier events, for a job name reused across
launches. Run it as a background command and Claude Code wakes the session when it exits. `launch.py` and
`with_slot.sh`, which calls it, log `end rc=<code>` themselves, so a slot job needs no one watching.

## learn.py

One JSON line per record in `learn_log` (default `~/.devstack/learning.jsonl`; never rotated, unlike the event log):

| Record | Written by | Holds |
|---|---|---|
| incident | `finding` (a fixed review blocker or should), `scan` (in each `loop.py status`: a FAIL verdict or an `end` whose rc is not 0, `changed`, `no-slot` or `cancelled`, in the last 7 days of the event log, once per job and kind) | id, source, what, repo, severity |
| decision | `decide`, or `finding` naming an existing lint | the incident, `lint` (new), `widened`, `missed` (an existing lint should have caught it: a repeat) or `none` with why; a lint id must exist |
| hit | `hooks.py` when bash-guard denies an L15 heredoc or comment-check flags L145 or an `autolint.py` lint | lint, where |
| false | `false <Lnn> "<why>"`, when an automatic check flagged correct work | lint, why |
| timing | `slots.py release` after a run that exited 0 (`launch.py` passes the exit code), or `holders` dropping a job past twice its estimate | job, class, expected and actual minutes |
| peak | `launch.py` after every run, failed ones included | job, peak GB, exit code |

`report` (and the status line) gives open incidents and the oldest age, repeats per lint in 30 days (an incident counts once per lint), hook hits in 30
days, checks that are often wrong (two or more false alarms, at least a third of the hits: narrow or drop them), the enforced share of all lints, "make a check" (lints missed twice or more that no tool enforces) and, per job
class, the median actual/expected time.

## tidy.py

`tidy [status] [folder]` prints what the status block shows under `tidy:`: working files over their limit (`LIMIT_KB`), more than 20
backup files (`.bak`, `.orig`, `.rej`, `~`; the scan stops after 1.5 s and then says "or more"), and a project whose CI workflows name
more than one operating system. It deletes nothing.

`tidy trim <file> [--keep-kb 24]` lists the headings, and the lines that may still matter, in the older part. With
`--carry <file> --apply` it appends that part to `<name>-archive.md` byte for byte, checks that it is there, and leaves the title, the
carried text, one line pointing to the archive, and the newest entries. `--carry none` says that nothing needs to stay. A line another
session adds meanwhile is kept; a file rewritten meanwhile is left alone. The archive is kept out of git when the file was. `brief.py`,
the dashboard's trail and `memlint.py prune` read the archive too.

## worktrees.py

`worktrees [status] | clean [--apply] | conflicts`, with `--into main` and `--idle-hours 24`. A worktree is safe to remove when all of
these hold; anything else is kept and the reason printed:

- merging its commit into `main` would change nothing (`git merge-tree`), so a squashed or rebased branch counts as merged too;
- it has no edits, no untracked files, no ignored files except caches a tool makes again (`CACHES`), and no file git was told to
  ignore changes in;
- it is not locked, not the current folder, and not used in the last day: a worktree an agent just made looks merged and clean too.

`clean --apply` first renames the folder and back on Windows, where that fails while a program uses it, then deletes the caches without
following links, then runs `git worktree remove` without `--force`. Branches are never deleted.

`conflicts` merges every two worktrees, and each with `main`, in memory. Edits to tracked files count even before they are committed
(`git stash create` makes a commit of them that nothing points to); new files count once git knows them. Exit code 1 when any two
conflict. Two changes that merge cleanly can still break each other: that is what `safemerge.py` tests.

## rooms.py

Gives each project folder and git worktree a place of its own: 10 ports from 20000 up, a name such as `shop_7`, a temp and a cache folder.
`rooms run <command>` passes them on as `PORT`, `ROOM`, `TMPDIR`/`TMP`/`TEMP` and the settings of `rooms set`, and fills in `{port}` and
`{name}`. Ports are tried before they are handed out, and a number is never given to another folder. `--only <name>` waits for something there
is one of, such as a GPU. It imports no other tool here. Only commands started through it are covered; in Claude Code, a hook
refuses a known server command whose port is taken and gives the `rooms run` line (`rooms` setting); [the part's page](../../standalone/rooms) says more.

## ready.py

`ready product|research` lists what a project lacks before others can use it, and `ready split <folder>` and `ready merge <project>` list imports, and the settings, config keys, tables,
data files, ports and addresses both sides name (tests left out). Names built at run time stay unseen. They list what
ties or clashes. Each comes with a request for an agent. It changes nothing, never prints a secret, and looks only at files git would publish.
It checks for signs: a test file may test nothing, and an import scan misses ties through data, settings or deployment.

## safemerge.py

`safemerge [--into main] [--land] <branch> <test command>...` makes a detached worktree of `main`'s tip in the temp folder,
merges the branch there with `--no-commit --no-ff`, and runs the test command in it. Without `--land` it stops there and
only removes the worktree. With it, the merge is committed there (so the repo's commit hooks run, and a queued repo's guard
refuses it) and `main` moves from the exact commit that was tested: by a fast-forward in the worktree that has it checked
out, else by a compare-and-swap of the ref. If `main` moved meanwhile, all of it starts again, 3 times at most. It is the
one-computer counterpart of `taskgraph.py land`, which needs a shared repo with a required check; it does not push or touch
claims. A test that writes to tracked files does not change what lands.
