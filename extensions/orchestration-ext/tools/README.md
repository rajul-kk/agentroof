# Orchestration extension tools

On only where the machine installed `orchestration-ext` and the project is listed in `orchestration` in `~/.devstack.json`. Each imports the core tools from `../../../tools`.

## ps.py

`devloop.py ps [--json]`: one row per thing that runs, across every project `resume.py` finds (the config's
`tasks.json`, each one claimed in the event log, each one a recent session worked in). Columns: kind, id, project,
state, detail.

| Kind | Rows | State |
|---|---|---|
| `session` | each agent id holding claims, with a transcript here | `running` (its id is in a running command line), or `idle <n> min` since its transcript last changed; `PAUSED` when a pause covers it |
| `claim` | claims whose holder has no session here (a delegated thread, another machine) | `no session here` |
| `agent` | each registry agent; detail: roles, channel, its open handoffs | `in service` or `down until <t>`; `PAUSED` |
| `handoff` | each one sent or replied | `sent`, `expired`, `replied` |
| `job` | each slot holder | `running`, or `overdue` / `process gone` for a stale one, shown, not removed |
| `service` | each entry in `services` | as `services list` |

A session row names the open handoffs sent for tasks it holds in that graph ("waits on"). It only reads: stale slot holders are left for
`slots.py` to clear, and one broken source gives one `error` row without hiding the others.

## usage.py

`usage.jsonl` beside the event log: one line per use (time, resource, amount, note), appended under a lock and
never rotated, so a budget's window always has its whole history. `handoffs.py send` appends a run with an attempt id; it counts only once the matching handoff is saved.
Keep `handoffs.json` alongside the journal. Older entries and manual uses have no attempt id and count directly;
`usage add <resource> [amount [note]]` records anything else (GPU hours, a paid run). `budgets` in
`~/.devstack.json` (`{"<resource>": {"limit": 30, "per": "7d", "warn": 0.8}}`, none by default) sets a limit per
rolling window; `usage list` shows each budget's use and level (WARN at `warn` of the limit, OVER at it) and any
resource with no budget over the last day; the status block shows a `usage:` line only for budgets at WARN or OVER,
or a bad `budgets` entry. Budgets only warn: nothing is refused. A run count is a proxy for a provider's quota, not a
reading of it.

## inbox.py

`devloop.py inbox [--grouped] [--json]` reads the projects discovered by `resume.graphs`, without sending or acknowledging
anything. It lists ready tasks for the owner (any `owner` but `agent`, such as `owner` or `student`) and each distinct line beginning `Owner: ` in the project's
`handoff.md`, plus expired handoffs and WARN/OVER budgets. `--grouped` organizes approvals, decisions, blockers
(including graph problems, down agents and open incidents), budgets, active flags and errors, reusing `loop.core_inbox_items`. Remove the question line once settled. JSON maps
alert ids to text. A broken graph or ledger yields an error item; discovery depends on the same recent activity
as resume. Keep sensitive details out of questions and task descriptions if you enable forwarding.

Optional settings in `~/.devstack.json` (both default to `[]`):

    "notify": ["/absolute/path/to/notifier", "--stdin"],
    "quiet_hours": ["22:00", "08:00"]

Only `tick` delivers, after services. It runs the argv directly, passing one UTF-8 digest on stdin, with a
15-second timeout. Quiet hours use local 24-hour time, start inclusive and end exclusive, and can cross midnight.
An empty command disables delivery, and so does the `quiet` flag (the dashboard's alerts switch) while it is set:
items that arrive meanwhile are marked delivered, so clearing it sends no backlog. Under the tick lock, `notified.json` beside the event log remembers delivered
ids until a successful source read no longer shows them. A damaged cache may repeat alerts. WARN and OVER are
distinct; a change in usage within a level is not another alert. Items that clear during quiet hours need no delivery. A failed command leaves new items pending;
look for an `inbox error` event. A crash after delivery but before saving can repeat a digest.
