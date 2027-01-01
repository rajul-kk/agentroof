# Agents and sessions: who does what, and what keeps running

The list of every tool is in [../README.md](../README.md).

## flags.py

The owner's standing instructions as data: each flag has a name, a scope (`all`, `project:<absolute folder holding tasks.json>`, `agent:<x>`), a reason, the time set and an optional expiry (`--for 30m|8h|2d`); `--here` binds to the resolved folder of the nearest `tasks.json` above the current folder.
Use `--here` or `--scope project:<absolute-folder>` for a project grant. `can` refuses another project's scope.
Legacy short project names still match existing pauses in all same-named folders. Reissue old short-name away grants with `--here`;
clear old flags by their original scope. They live in
`flags.json` beside the event log (not in the log, which rotates), written atomically under a lock; each set and
clear is also an `owner` event. Expiry is checked wherever a flag is read, so nothing has to run to end one. A
damaged file reads as a pause of everything. Repair it or explicitly clear the global pause to reset it; other writes are refused. `loop.py status` lists every live flag,
a pause first as a PAUSED line. `agent:<x>` covers an agent id `<name>:<session>` when `<x>` is the whole id or
either part, and a registry agent of that name; `away` takes no agent scope (an agent has no owner questions of
its own).

| Flag | Read by | Effect |
|---|---|---|
| `pause` (`devloop.py pause`) | `hooks.py stop`, `resume.py run`, `agents.py for`, `handoffs.py send`, `ps.py`, the status block | sessions in its scope may stop, none is resumed; a registry agent paused by name or by a pause of `all` gets no new handoff and `for <role>` skips it (a project pause leaves agents alone); running and queued jobs are not touched |
| `quiet` (the dashboard's alerts switch, or `flags.py set quiet`) | `dashboard.py`, `inbox.notify` (extension) | no desktop alert and no `notify` digest; what arrives meanwhile is marked as sent, so clearing it sends no backlog |
| `away` (`devloop.py away`, `back`; extension) | `flags.py can <power>`, the status block | only in a project opted in to `orchestration-ext`; the owner is away: in its scope an agent may take the owner decisions named in `away_powers` in `~/.devstack.json` (empty by default, so none), tagging each `decisions.md` row with the line `can` prints; any other owner question goes in `handoff.md` and the agent works on |

## agents.py

The agents this machine can hand work to, in `~/.devstack.json` under `agents`: `{"<name>": {"roles": [...],
"channel": "<thread id, or delegation route: tool, provider, model>"}}`. Roles are the names in the `orchestration` Roles table (`reviewer`,
`triage`, `writer`, `search`) or any other name a skill asks for; an agent lists them best first, so `agents.py for reviewer` names first those
for whom reviewing comes earliest in their list. Unknown fields, a missing or empty `roles` and wrong types are
refused with the agent's name. `devloop.py agents list|for <role>|down|up` runs it.

An agent that is out of quota or failing is marked down for a while (`agents.py down <name> [--for 5h] [reason]`,
5 hours by default, or `up <name>` to undo it), in `agents-state.json` beside the event log; `handoffs mark <id>
quota` does this for the handoff's agent, and so does `mark <id> failed --for <duration>` (`30m`, `5h`, `1d`). `for <role>` leaves a down agent out, so the next agent of that role
takes over, and lists it in parentheses; the status block shows each down agent until its time runs out.

## handoffs.py

Every review, triage or piece of work sent to another agent, in `handoffs.json` beside the event log (written
atomically under a lock); one sent `--task <id>` also records the `tasks.json` above the cwd (or the config's `tasks`; refused with neither), so `ps` ties it to
that project's task. The sender records each state; the recipient only runs the line `send` printed
(`eventlog.py emit handoff-<id> end findings=N`), which wakes a `wait`. States: `sent`, then `replied` (back, not
yet triaged), `quota` or `failed`; `replied`, then `triaged` or `failed`; `failed`, then `replied` (a late reply); each with a note, and `mark` refuses any
other step; a `sent` one past its due time (`--due`, 45 minutes by
default) reads as `expired`, computed when read, so nothing has to run to expire it. `send` refuses an agent missing
from the registry, an id with characters other than letters, digits, `_`, `.` and `-`, and any previously used id, including completed or failed ones. Use a fresh id for each retry. `wait <id> ...` returns at once for one already marked, and otherwise when each has an end
event since it was sent, or when the last falls due. `list` shows the open ones (`--all`: every one); the status block lists them,
an expired one as EXPIRED. In a project opted in to `orchestration-ext`, each accepted `send` also counts one run for that agent in `usage.py`.

## services.py

What this machine keeps running, in `~/.devstack.json` under `services`, each `{"start": [argv], "cwd": "..."}` plus
either `"lock"` (a daemon: alive while some process holds an OS lock on that file) with an optional `"marker"` (a
file the daemon keeps while it should run, so a stop by the owner, who deletes it, reads as `stopped`, not `down`), or
`"every_min"` (a periodic command). `~` is expanded in every path and argument; a relative `lock` or `marker` is
under `cwd`, as the daemon sees it. A daemon must take its own lock, so a second start exits at once; a periodic
command is run to completion, with `every_min` as its time limit. Output goes to `service-<name>.log` beside the event
log. For example:

    "services": {
      "commit-timer": {"start": ["pythonw", "<skills>/modules/commit-queue/tools/commitq.py", "run"], "cwd": "~/.commit_schedule",
                       "lock": "timer.lock", "marker": "TIMER_RUNNING"},
      "resume": {"start": ["pythonw", "<tools>/resume.py", "run"], "every_min": 15}}

`devloop.py tick` is the one command the OS schedules (every 15 minutes, or as often as the shortest `every_min`): it
starts each daemon that is `down` (lock free, marker present or none set), then runs each periodic command that is
`due` (its last run started at least 0.9 x `every_min` ago, so a 15-minute command runs at every 15-minute tick),
recording the start of each run in `services.json` beside the event log; each start, run (with its exit code) and
error is a `services` event, and one service's error never stops the others. A second tick while one runs exits at
once. `services list` shows each state (alive, down, stopped, due, ran <time>), as does the status block; `services
start <name>` starts one now, even a stopped daemon, and `services start` starts everything that is down or due; both
refuse while a tick runs. A daemon with a marker that has never run reads as `stopped`: start it
once with `services start <name>`. Names other than letters, digits, `_`, `.` and `-`, unknown fields, empty paths or arguments, a missing `start`, both or neither of
`lock` and `every_min`, `every_min` not a positive number, and `marker` without `lock` are refused.

## resume.py

It watches every project, with no list to keep: the graphs are the config's `tasks`, each graph named in the event
log's `taskgraph` claim and renew events (`taskgraph.py claim` writes one, with the graph's full path), and the
nearest `tasks.json` above the last `cwd` of each transcript written in the last 3 days. `check` and `run` take one
`tasks.json` to look at that graph only.

`resume-state.json` beside the event log keeps ordered park/wake state and launch reservations under one lock.
On first use it imports events still available in the current and previous logs. A reservation is stamped under the
lock and raised to the clock after its write, so a scheduler suspended in between counts from when it landed. A failed
spawn releases exactly its own reservation;
a crash between reservation and launch conservatively consumes capacity until expiry.

For another harness, `session_adapter` can name an absolute path to an owner-supplied Python file. Its `transcripts(prefix)`
returns activity file paths for matching session ids (empty prefix: all); modification time measures activity.
`identity(path)` returns `(full_id, cwd, account)` as strings and `running()` returns a collection of live full ids.
The adapter replaces the default file layout and process-name check for discovery, claims, resume and `ps`.

A session is due when it claimed or ended a task in the graph, still holds one or has free agent tasks, its
transcript (`projects/*/<session id>.jsonl` under each of `account_dirs`) has been idle `resume_idle_min` (30)
minutes, it is not parked, and no running process names its full id on its command line (a session quiet while it
waits on a job is still alive; resuming it would start a second copy). A session is parked when its last stop gave a `Stopping:` reason; it is due again once a job
finishes after that stop, or a task in its graph is marked done (a dependency it waited on). `check` lists due sessions, as does the status block's "resume due" line.

`run` first keeps the claims in step with their sessions, in every graph: a claim with under an hour left whose
session is still running and wrote to its transcript within the 4-hour lease is renewed (so a working session's
claim never lapses unnoticed), and an expired claim whose session no longer runs and has been idle
`resume_idle_min` is released with the holder recorded as `ended_by`. Claims by agents with no transcript under
`account_dirs` are left alone. "Running" means a process names the session id on its command line (a resumed or
relaunched session); one started without its id there is never renewed, so it renews its own long claims. Each change is an event-log line (`resume upkeep`). This part needs no
`resume_cmd`. It then launches `resume_cmd` for the first due session across all graphs (task holders first), at
most once per `resume_idle_min` per session and at most `resume_max_per_day` (6) times in any 24 hours, detached, in the transcript's last `cwd`, filling in `{session}` (the full id), `{prompt}` (read `handoff.md` and the
snapshot, then carry on), `{cwd}` and `{account}` (the account dir the transcript is under); `resume_env` adds
environment variables with the same fields, such as `{"CLAUDE_CONFIG_DIR": "{account}"}` so each session resumes on
its own account. A session whose project, or everything, is paused is not launched; its claims are still kept. `resume_cmd` is empty by default because launching agents uses quota; `run` then only keeps the
claims. Run `resume.py run` every 15 minutes either way: as a periodic service (`services.py`), or on its own, on
Windows a Task Scheduler task running `pythonw <tools>/resume.py run`, elsewhere a cron line
`*/15 * * * * python3 <tools>/resume.py run`. To resume
sessions too, set `resume_cmd` in `~/.devstack.json` (for example `["claude", "--resume", "{session}", "-p",
"{prompt}"]`, plus the permission mode the owner allows for unattended runs).

A session that is still open (T3 Code and similar keep the agent process alive between turns) is never resumed;
for those, the agent itself waits in the background on what it needs (`eventlog.py wait run:<id>` or
`task:<id>`) and is woken when it ends.
