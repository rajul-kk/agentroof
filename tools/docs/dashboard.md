# What you see: the status call, the dashboard and the main command

The list of every tool is in [../README.md](../README.md).

## dashboard.py and mcp_server.py

`dashboard.py` (`devloop.py dashboard [--port 8765] [--tasks <tasks.json>] [--no-open | --app | --once | --shortcut]`)
serves a single-file page bound strictly to `127.0.0.1` (other `Host` names refused, strict CSP, `nosniff`, no
`innerHTML`, notes and trails only for listed project paths, no secret values or claim tokens). It calls
`loop.status(..., scan=False)` so reads never write to `learning.jsonl`, and falls back to core-only inbox and `ps` views
when `orchestration-ext` is off. Its only writes are the `POST` routes below; each needs `Origin` equal to the page's
own, the `X-Devloop-Token` the server put in that page (new at each start) and a JSON body, so another site's page
cannot send one. An answer takes the project's task lock, appends a `decisions.md` row (creating the file if needed),
then removes the matching `Owner: ` line from `handoff.md`. Agent sessions write those files without that lock, so a
session rewriting `handoff.md` from an older read at the same moment can bring the question back; answering it again
adds a second row.

| Route | Returns |
|---|---|
| `/` | the page with the snapshot already inside, so the first paint needs no second request |
| `/api/snapshot` | everything but the notes; `304` when nothing changed, `?refresh=1` also rereads the machine facts |
| `/api/notes?project=<path>` | `handoff.md` the ends of `context.md` and `decisions.md`, and the project's lints by category |
| `/api/ready?project=<path>&kind=<product or research>` | what `ready.py` finds missing, run when asked |
| `/api/graph?project=<path>&at=<module, folder or file>&against=<commit>` | the import graph's `boxes` and `links`, a `note` on what was left out and the `places` that `at` can name; `at` and `against` are optional |
| `/graph.js`, `/elk.bundled.js` | the scripts that draw it, loaded on the first drawing |
| `/api/trail?project=<path>&task=<id>` | the events in the last megabyte of the event log, the `decisions.md` and `context.md` lines and the git commits that name a task |
| `/manifest.webmanifest`, `/icon.svg` | what a browser needs to install the page as an app |
| `POST /api/answer` `{project, question, answer}` | the new decision id; `409` once the question is gone, `503` while the task lock is held |
| `POST /api/decide` `{project, task, answer}` | records the answer to a task that waits on the owner (`decide`; for a goal's plan `approve`, which takes only a yes); `409` once it no longer waits |
| `POST /api/ambition` `{project, text}` | adds the text as the project's next ambition and returns its id |
| `POST /api/quiet` `{on}` | sets or clears the `quiet` flag |
| `POST /api/settings` `{project, set: ["name=value"]}` | the same for `settings` and `projects`; an empty `project` means every project |
| `POST /api/loop` `{preset, set: ["step=value"]}` | the change to `loop` as a diff, writing nothing; the same body plus that `diff` writes it with `onboard.apply_config` (backup, rollback record) and logs an `owner` event with `source: dashboard`; `409` when the config no longer gives that diff |

The snapshot also carries each project's stuck tasks, loose ends (`upkeep`) and folder size (`disk_gb`, measured once an hour), `sharing` (memory used by each
queued job's process tree, given to the project whose folder its `queued` event names, then the biggest other programs), the last 24 hours of jobs from
the event log and slot holders (a holder past its expected minutes, stretched by its class's measured ratio but never
shrunk, is overdue), the learning numbers with eight weekly counts, each git project's `code` (its `codegraph.counts`, scanned in the
background and again only when its commit or Python files change, and its last five untangle receipts' counts and five speed checks; `--once` leaves it out),
the T3 Code threads behind claims (read from
T3's own database, read-only; anything unexpected there gives none) and `alerts`, the ids the page turns into desktop
notifications while it is open. The page remembers the ids it has shown in `localStorage`, so it alerts only on new
ones, and shows none while `quiet` is set.

The Threads page (`#/threads`, `threads` in the snapshot) has one row per agent thread that was active in the last 24 hours or holds a task: its project and tasks,
what it costs and, in this order, whether it is asking the owner something, its last turn failed, it is working, its task waits for a job, or it is idle.
States come from T3 Code's database; a session without a T3 thread goes by its transcript (`working` when written to in the last 2 minutes). An idle row shows the
thread's last `Stopping:` line when that ended its last turn. A question an agent only wrote in its reply is not seen as a question. Costs are the last 24 hours of Claude Code tokens, helpers included, at
list price; they are added up in the background, so they appear a little after the first start and never in `--once`.

A task in progress is moved by a job (`job`, or `queued` while it waits for memory) when a queued job names it (`--task`), or was started from its project by an
agent that holds no other task there; by an agent (`agent`) when the holder's transcript changed in the last 10 minutes; else it is `quiet`, or `nobody` when its claim ran out. Tools without
transcripts count as working while their claim lasts. Costs: [tasks.md](tasks.md).

A running task is in review when it has a pull request (`prs`), an open `review` handoff names it, or it is a goal's final check. A failed check, a failed or late job, a lint missed again, a gap for others and the Code tab each have a button that copies a prompt for an agent (in a chat it sends it). The buttons change nothing themselves.

Projects come from the task lists named in the event log, recent sessions, `orchestration` and the folders in `names`.

Task files are read on every request. Finding projects and reading machine facts is slower, so that part is kept for 30
seconds and then renewed in the background; past two minutes a request waits for a new copy. `dashboard_views.py` turns the records into plain data,
`dashboard_state.py` keeps the snapshot fresh and `dashboard.py` serves it. The page and icon live in
`dashboard_page.py`.

`mcp_server.py` speaks MCP over stdio. Its tool `devloop_dashboard` returns a summary of a few lines for the model and
points to the resource `ui://devloop/dashboard`, the same page, for clients that support MCP Apps. Inside a frame the page
takes its data, theme and refreshes from the host, and leaves out the notes tabs, trails and alerts. Once a tool file is newer than the server's
start, each request is answered by a new process, since a chat keeps its first server for as long as it lives. It has no token, so
an answer typed there goes to the thread as a message instead of to the records.
