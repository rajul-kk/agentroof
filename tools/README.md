# Tools

Small stdlib scripts behind the dev loop. Each file's docstring holds its one-line purpose and usage; the page named under
each heading holds the behaviour. The [guide](docs/guide.md) says how the whole suite is used and set up.

## Tasks

Details: [docs/tasks.md](docs/tasks.md)

| Tool | Job |
|---|---|
| `taskgraph.py`, `ambitions.py`, `questions.py` | task graph: order, claims, waves; the ambitions its tasks serve; what a task asks the owner |
| `hub.py` | the git side of a task list several computers share (used by `taskgraph.py`) |
| `planpage.py` | `plan.md`, the readable page written from `tasks.json`, and the notes on tasks and ambitions |
| `brief.py` | a read-only restart brief for one task (`devloop.py brief <tasks.json> <task>`): claim, lease, pause, evidence state, its note or goals.md section, decisions.md ids, the newest three context.md lines and its handoffs (each labelled current or earlier attempt by send time against the claim's start, with the recipient's end event, searched in the current and rotated event logs, shown apart from the reply and triage state); one JSON line of at most 1,024 bytes: long lines and the pause reason are cut, then the oldest list entries and the largest fields are dropped, each named under `omitted` |
| `taskboard.py` | the task graph as one command for people and agents without the rest of devloop |

## Jobs

Details: [docs/jobs.md](docs/jobs.md)

| Tool | Job |
|---|---|
| `slots.py` | job slots with a RAM budget, and the queue in front of them: who goes next (`queue_order`, `priority`) and who may pass |
| `launch.py` | run a command under a slot, detached, with a run id, pinned input files and its measured peak RAM |
| `jobq.py` | the queue as one command for people and agents without the rest of devloop |
| `sweep.py` | resume a sweep by finished case, keyed on the case inputs and the code hash |
| `with_slot.sh` | `launch.py --fg` under its older name |
| `proc.py` | starts a program detached (on Windows also outside a session's job object, so ending the session does not stop it) or measured for peak RAM, and finds Git's `bash` on Windows |

## Agents and sessions

Details: [docs/agents.md](docs/agents.md)

| Tool | Job |
|---|---|
| `agents.py` | the agent registry: each agent's roles, best first, and its channel |
| `handoffs.py` | the ledger of reviews, triage and work sent to other agents, until each is triaged or flagged |
| `resume.py` | keeps claims in step with their sessions and resumes a session gone idle with work left |
| `services.py` | the daemons and periodic commands this machine keeps running, and `tick`, which starts and runs them |
| `flags.py` | the owner's flags: named states with a scope and expiry (pause, and the ones built on it) |
| `usage.py` (extension) | runs and units used per agent or resource, warned against the owner's budgets |

## Checks

Details: [docs/checks.md](docs/checks.md)

| Tool | Job |
|---|---|
| `hooks.py`, `gitguard.py` | harness hooks and git hooks that enforce the hard rules |
| `autolint.py` | finds mistakes the lints record, by reading code: in the edit hook, or on files and folders |
| `claimcheck.py` | lists a write-up's numbers that no data file it cites holds |
| `memlint.py` | drift checks for memory files and the lint lists; ranks the lints that fit given files |
| `receipts.py` | a record that each loop step ran, the last review tied to the content being committed |
| `skillcheck.py` | the skills folder is complete and linked into every harness |

## Code health

Details: [docs/code-health.md](docs/code-health.md)

| Tool | Job |
|---|---|
| `codegraph.py`, `boundaries.py` | import graph, its loops and git co-change for untangle |
| `separation.py` | each Python file's role (shared, part, entry, test), purpose and links, and which are worth a look |
| `graphview.py` | draws the import graph (modules, inside one, one file, or what changed since a commit) and checks modules for loops |
| `bench.py` | is the working tree faster than a commit, with the same output, no more memory and no new tangles |

## Records and tidying

Details: [docs/records.md](docs/records.md)

| Tool | Job |
|---|---|
| `eventlog.py` | append-only event log shared by jobs and sessions |
| `learn.py` | the learning log: incidents, what each taught, lint hits, false alarms, job timing |
| `tidy.py` | names notes grown too long, backup clutter and projects that run on several systems; shortens a note without losing a line |
| `worktrees.py` | removes only worktrees that hold nothing unsaved; lists the ones that will conflict |
| `rooms.py` | gives each folder and worktree its own ports, names, temp and cache folder |
| `ready.py` | what a project lacks before others can use it, and what splitting or joining projects touches |
| `safemerge.py` | tests a branch combined with the newest main before main moves |

## What you see

Details: [docs/dashboard.md](docs/dashboard.md)

| Tool | Job |
|---|---|
| `devloop.py` | one command for the rest: `status`, the owner's `pause`/`unpause`, the task-graph verbs on the `tasks.json` above the cwd, and the other tools by name |
| `loop.py` | one status call: the project's standing rules (`Standing:` rows of `decisions.md`) and loose ends (branches of the last 7 days not merged into HEAD, other worktrees with uncommitted changes; at most 5), what to tidy, tasks, jobs that did not end well in the last 3 days (`--json` has all), machine and the five programs using the most memory, commit timer, watches, memory drift, usage warnings (extension) |
| `dashboard.py`, `dashboard_state.py`, `dashboard_views.py`, `dashboard_page.py` | local web dashboard (`127.0.0.1`): what needs the owner (with answers to open questions) and what they put off, running work, each project's tasks, plan and notes, the machine, job timeline, learning trend and desktop alerts |
| `mcp_server.py` | MCP server whose one tool shows that dashboard inside a chat |
| `inbox.py` (extension) | owner tasks, questions and alerts; optional tick delivery |
| `ps.py` (extension) | one table of what runs: sessions and their claims, agents, open handoffs, jobs in slots, services |

## Setup

Details: [docs/setup.md](docs/setup.md)

| Tool | Job |
|---|---|
| `install.py` | link skills and add hooks, with rollback |
| `onboard.py`, `detection.py` | autonomy presets, the owner's loop, enrollment and rollback; what the machine has, read without changing it |
| `suite.py` | the installed package's `devloop` command: `setup` downloads the suite and runs `install.py`, anything else runs `devloop.py` |
| `pack.py`, `hook.sh` | the plugin manifests, written from the skill tree; the plugin hooks' Python launcher |
| `stackconfig.py` | per-machine settings over portable defaults |
| `stalelock.py` | file locks and atomic writes |
| `selftest.py` | every test of the stack, a few parts side by side, on settings of its own; the test command for `safemerge --land` |

The tools marked (extension) are in `extensions/orchestration-ext/tools/`, documented in its [README](../extensions/orchestration-ext/tools/README.md); they work only where that extension is on. Each extension's `provides.json` names its commands and the functions the core may call
(`stackconfig.extension`); the core never imports an extension by name. Acceptance evidence and the
`quality` comparison are in `extensions/evidence-ext/tools/` ([README](../extensions/evidence-ext/tools/README.md)), and the hypothesis review loop in
`extensions/devloop-research/tools/` ([README](../extensions/devloop-research/tools/README.md)).
