# Guide: settings, the loop and everything the README leaves out

The list of every tool is in [../README.md](../README.md). `devloop <command>` and `python tools/devloop.py <command>` are the same.

## More than one account or tool

A first `agentroof setup` lists every Claude Code account folder in your home folder: `~/.claude`, and any `~/.claude*` that holds a
`projects` folder and a `settings.json`. Each gets the skills, the hooks and the always-on rules, and all share one memory folder, one
event log and one job queue. To add one later, or another tool, add its folders in `~/.devstack.json` and run `agentroof setup` again:

| Key | Takes | For a second Claude account | For Codex |
|---|---|---|---|
| `harness_skill_dirs` | where the tool looks for skills | `~/.claude-work/skills` | `~/.codex/skills` |
| `account_dirs` | Claude folders that get hooks | `~/.claude-work` | none: the hooks are Claude Code's |
| `instruction_files` | files that get the always-on rules | `~/.claude-work/CLAUDE.md` | `~/.codex/AGENTS.md` |

Write full paths. `devloop agents` can record an agent or account as out of quota, so the next one listed gets its work; it does not
switch accounts for you.

## Installing by hand, or as plugins

```bash
git clone https://github.com/rajul-kk/agentroof.git ~/.claude-shared-skills
cd ~/.claude-shared-skills
python tools/devloop.py detect        # what is on this computer, read-only
python tools/install.py               # preview
python tools/install.py --apply       # prints a rollback record
python tools/install.py --rollback <record.json>
```

```bash
claude plugin marketplace add rajul-kk/agentroof
claude plugin install devloop@agentroof        # core workflows, rules and hooks
claude plugin install devloop-skills@agentroof # or only the skills that work alone (explain, handoff): no hooks, no setup
claude plugin install jobs@agentroof           # optional add-ons: jobs, commit-queue, orchestration-ext, evidence-ext, devloop-research
```

- Plugins bundle the Markdown instructions and editor hooks. They do **not** create `~/.devstack.json`, write your local notes file (`LOCAL.md`), configure projects, or start background timers. Run `python tools/install.py --apply` from a clone for those.
- Core skills are also packaged in `.codex-plugin/plugin.json` and `.agents/plugins/marketplace.json`. Linking skills does not install editor hooks in tools that do not support them.
- Add-on plugins stay inactive until you add their name to `"modules"` in `~/.devstack.json`.
- If you add or change a skill, module, or hook in this repo, run `python tools/pack.py` to refresh the plugin manifests (tests fail if they are stale).

## Guided setup and configuration

Your machine-wide settings live in **`~/.devstack.json`** (or the file named by `DEVSTACK_CONFIG`). Unknown keys are rejected loudly so typos cannot silently fall back to defaults.

Say `use devloop` on an unconfigured machine and your assistant walks you through these; each is also a command or a key you can edit:

1. **Autonomy preset** (`"autonomy"` key in `~/.devstack.json`):
   - `supervised` — no automatic stop nudges (`stop_nudges: 0`), idle check at 60 min, no automatic relaunches (`resume_max_per_day: 0`).
   - `balanced` — moderate nudges (`4`), idle check at 30 min, up to `4` relaunches/day.
   - `autonomous` — full nudges (`8`), idle check at 15 min, up to `12` relaunches/day. *(Automatic relaunch still stays off until you explicitly configure `resume_cmd`, because launching sessions uses quota.)*
   Presets preserve any value you already customized unless you pass `--force-preset`.
2. **Project and assistant enrollment**: add a project folder to your default task list or to `"orchestration"`, or register other assistant threads/reviewers under `"agents"` (`onboard enroll-project`, `onboard enroll-agent`).
3. **Memory, concurrency, and budget limits** (edit the keys in the file; a bad value is refused when it is read):
   - `"resources"` sets how many `light`, `medium`, and `heavy` jobs can run at once, how much RAM stays free for the OS (`os_reserve_gb`, default `4`), and safety margins (`margin_gb`, `medium_min_free_gb`). `SLOTS_*` environment variables override config for a single run.
   - `"budgets"` sets warn-only usage limits over rolling windows (for example `{"runs": {"limit": 10, "per": "7d", "warn": 0.8}}`). Warnings appear once `orchestration-ext` is enabled for the project.
4. **Safety toggles**: e.g. `block_hand_pushes` to prevent accidental manual pushes.

### Choosing your own loop

By default every change runs the whole loop: lints, a review round (your assistant's review, a second model's
review and a triage agent's first pass), cleanup, lessons, docs, a last review and tests. The `"loop"` key turns
steps off. Two presets come ready:

| Preset | What runs |
|---|---|
| `full` (the default) | everything |
| `no-triage` | everything except the triage agent's first pass; the assistant labels each finding itself |

```bash
python tools/devloop.py onboard loop no-triage                       # preview
python tools/devloop.py onboard loop no-triage --apply               # write it
python tools/devloop.py onboard loop full --set review=self --apply  # your own: one review, no second model
```

Each `--set step=value` changes one step: `lints`, `speed`, `triage`, `untangle`, `learn`, `docs`, `last_review` and `tests`
take `on` or `off`; `review` takes `panel` (yours plus a second model's, the default), `self` (yours only) or `off`.
Lints only, for example, is `onboard loop full --set speed=off --set review=off --set triage=off --set untangle=off --set learn=off
--set docs=off --set last_review=off --set tests=off`. The dashboard's Machine view
has the same choices under "Your loop": it shows the exact change first, then writes it when you press "Apply this
change". The session status shows a `loop:` line whenever the loop
is not the full one. Off steps get no receipt and the commit queue stops asking for them. An invalid setting runs the
full loop. Assistants never change the setting themselves. Registered gates and a task's evidence policy keep every
step, check and review they require.

Every `onboard` subcommand prints a diff and writes **nothing** until you pass `--apply`. Each applied write takes a file lock, saves a timestamped backup, writes atomically, and records a SHA-256 rollback file beside the event log (`devloop.py onboard rollback <record.json>` refuses to overwrite edits made afterward).

## Project files (plain text, kept in your project folder)

Each project using `agentroof` keeps a small set of untracked files so sessions stay in sync without cluttering git history:

| File | Purpose |
|---|---|
| `tasks.json` | The single source of truth for tasks, their status (`todo`, `running`, `done`, `dropped`), dependencies, shared resources (like a heavy job lock or a reviewer), and who currently holds each task. |
| `plan.md` | The plan as a page to read, written from `tasks.json` after every change (`agentroof page` starts it). It replaces the two files below, which older projects still keep by hand. |
| `goals.md` | Short-term work (1–2 days): one heading per task tagged `[task: <id>]`, saying what "done" looks like. |
| `ambitions.md` | What you want from the project, one numbered heading each (`a1`, `a2`), with a current confidence note. |
| `context.md` | Short running log of what happened, what launched, what failed, and what finished. |
| `decisions.md` | Append-only table of choices (who decided, why, evidence, and what a new row replaces) so later sessions do not undo them. A `Standing:` row also covers later work and is shown to every new session. |
| `handoff.md` | A concise brief for the next session: current goal, open questions for you (lines starting with `Owner: `, such as `Owner: (approve) ...`), running jobs, and the next action. |

To keep machine-specific details out of the shared instructions, your copy of **`LOCAL.md`** (created from `LOCAL.example.md`, gitignored) holds your local paths, repos, test commands, machine limits, and personal rules.

## How a typical work loop runs

<p align="center">
  <img src="../../assets/workflow.svg" alt="How one agentroof work cycle connects to the next session through shared project files" width="100%">
</p>

Give it a goal in the form above, or just say **"use devloop"** with a task. The assistant follows the same ordered sequence for each change. A small, clear change by one agent takes a short loop instead: code with tests, docs, one review, commit.

1. **Check state and relevant lessons** — reads status, the handoff brief, the task list, and any past mistakes ("lints") related to the files being edited.
2. **Claim one task** — takes a 4-hour lease in `tasks.json` under its own session ID so another thread skips it.
3. **Plan and implement** — keeps the change as small and complete as possible, using existing code and the standard library first, with minimal comments and tests for new behavior. Bug fixes start with a failing reproduction.
4. **Check speed** — if the change touches something the project has a benchmark for (any command named in its `bench.json`: a benchmark, an app start, a page build, a pipeline stage), compares old and new code side by side. Slower, more memory, different output or more tangled code is a regression to fix. A speed task keeps trying changes and keeps only measured wins.
5. **Review** — checks its own diff and, if a second assistant is configured under `"agents"`, sends a read-only review brief. Fixes confirmed blockers and real bugs; declines speculative or unreachable edge cases.
6. **Clean up** — removes unused code, imports, and temporary files left by the change.
7. **Learn** — records fixed review bugs or failed runs as open incidents until they become a reusable check, a widened lesson, or a noted one-off.
8. **Update docs and re-check** — fixes any documentation made stale by the change, checks that written numbers match real outputs, runs the tests, and records step receipts.
9. **Commit and log** — commits (or submits to a commit queue if enabled) and writes 3–5 lines in `context.md`.

**Pausing anytime:**

```bash
python tools/devloop.py pause --here --for 8h "taking a break"
python tools/devloop.py unpause --here
```

A pause tells sessions in that project (or everywhere, without `--here`) to finish the current step, write `handoff.md`, claim nothing new, and stop. Already-running jobs keep going.

## Optional add-ons

Turn add-ons on or off with `python tools/install.py --modules <comma-list|all|none> --apply`. Your selection is saved in `~/.devstack.json`.

| Module | What it adds | Notes |
|---|---|---|
| `jobs` | Shared RAM slots, a heavy-job lock, detached launches with pinned input hashes and measured peak memory (`jobq.py`, `slots.py`, `launch.py`) | Helpful on laptops or shared machines running parallel jobs. |
| `commit-queue` | A queue of commits that a timer makes and pushes at a human pace (`commitq.py`); git hooks refuse accidental hand commits/pushes in queued repos (`gitguard.py`) | Only needed if you run a commit scheduler. |
| `orchestration-ext` | Opt-in per project via `"orchestration"` in `~/.devstack.json`: unified owner inbox (`devloop.py inbox --grouped`), optional notifications with quiet hours, usage budgets, cross-project `ps` and delegated "away" decisions | Nothing turns on for a project until you list its absolute folder in `"orchestration"`. |
| `devloop-research` | A review loop for research: each hypothesis is written down first, attacked by an agent that did not propose it, and answered with evidence, until it survives, is narrowed or is dropped (`devloop.py hypothesis`) | "Survived" means no attack tried broke it, not that it is true. |
| `evidence-ext` | Tasks that can only be marked done with pinned proof (`acceptance` in `tasks.json`), and `devloop.py quality`, which runs the same tests on a commit and on your working tree and compares them | While it is off, a task that asks for proof can't be marked done. |

## The dashboard

The first view groups the tasks of all projects: waiting on you, in review, in progress, to do and put off by you, then how far each project is. One search box finds a task in any project. A task is in review while its review is out, its pull request is linked (`agentroof link <id> <url>`) or it is the final check of a goal. Type an answer under an open question and it becomes a row in that project's `decisions.md`, and the question leaves `handoff.md`. Open a project for its goals with their open tasks under them: each goal shows your "done when", your limits, how many tasks are done, the time spent on them and whether it waits for your yes, and each task says why it is not moving and links to the T3 Code thread that holds it. The Code tab says why each number matters, with a button that hands the fix to an agent. Finished work is under History, and the handoff, log and decisions under Notes. Long lists show the first few with "Show more"; a task's "Show its record" lists the commits, recent events, decisions and log lines that name it. The Machine view shows who is using the memory now (each project's jobs against what they reserved, and the biggest programs), the disk each project takes, and the last 24 hours of jobs, with any that failed or ran past their expected end, lets you choose your loop, and has a weekly chart of mistakes found, repeated and turned into lessons. The page updates by itself every 5 seconds.

The Threads view lists the agent threads of the last 24 hours: what each works on, whether it needs you, is working or idle, and what it cost at list price.

Desktop alerts announce new questions, tasks waiting for you, failed or late jobs and gate results, while the page is open somewhere (a page in a background tab checks once a minute). "Alerts on" at the bottom of the page turns every agentroof alert off with one click, including the extension's `notify` digest, and back on with another; "Allow desktop alerts" beside it asks the browser to show them. From a terminal: `python tools/flags.py set quiet "<why>"` and `python tools/flags.py clear quiet`.

The dashboard binds only to `127.0.0.1`, never reads or prints secret values from your config, and its reads never modify logs or learning files. It changes records in three ways only, all from its own page: an answer to an open question, the alerts switch, and a change of your loop. Those requests must carry the page's own origin and a token that changes each time the server starts, so another web page cannot send them.

### Installing the dashboard as an app

| Where | How |
|---|---|
| Its own window | `python tools/devloop.py dashboard --app` (Edge, Chrome or Chromium). The server stops about 10 minutes after the window closes. |
| Windows Start menu | `python tools/devloop.py dashboard --shortcut` adds a `agentroof` entry that opens the app window without a console. Delete the entry to remove it. |
| Any Chromium browser | Open the page and choose "Install" in the address bar. The server must be running when you open the installed app. |

### Using the dashboard in T3 Code

| What you get | How |
|---|---|
| The dashboard inside a chat, when you ask for it | Add an MCP server named `devloop` with command `python` and the absolute path to `tools/mcp_server.py` as its argument, then start a new thread and say "show the devloop dashboard". It has one read-only tool. Buttons on a task, and an answer typed under a question, send a message to the thread for the agent to act on. |
| The live page in the preview panel | Open this repository as a project and import the `Dashboard` action from `t3.json`. For another project, add an action that runs the same command with the absolute path to `devloop.py`. |

Other MCP clients can use the same server. Those without MCP Apps support show a short text summary instead of the page.

## Everyday commands

All tools run through `python tools/devloop.py`:

| Command | What it does |
|---|---|
| `devloop.py status [--tasks <file>] [--json]` | Show flags, ready/running tasks, jobs, RAM/disk, services, handoffs, memory/skill checks, and learning summary. |
| `devloop.py detect [--roots DIR ...] [--json]` | Read-only scan of config, machine resources, installed tools, projects, and active sessions. |
| `devloop.py onboard [status \| preset \| loop \| enroll-agent \| enroll-project \| rollback]` | Preview-first setup and configuration management. |
| `devloop.py dashboard [--port 8765] [--no-open \| --app \| --once \| --shortcut]` | Start the local web UI (`127.0.0.1`), open it as an app window, print one JSON snapshot, or add a Start menu entry. |
| `devloop.py goal "<what you want>"` | Add an ambition to the project in this folder. With "Done when: ..." and "Limits: ..." it also gets a plan you approve and a final check; add `Under: <ambition id>` to place it under a long-term ambition. `approve` records your yes to its plan, `met` closes it with the evidence, `ambitions` lists them all. |
| `devloop.py plan \| next \| claim \| renew \| release \| done` | Task-graph operations on the nearest `tasks.json` above the current directory. |
| `devloop.py hypothesis <new \| brief \| attack \| answer \| rule \| check ...>` | The hypothesis review loop (only where `devloop-research` is installed). |
| `devloop.py settings [name=value]... [--project <folder>] [--apply]` | What is switched on, for every project or one. |
| `devloop.py verify <task> <command>` | The command that must pass before the task counts as done. |
| `devloop.py lessons [list \| for <files> \| add \| import <project> \| promote <id>]` | This project's own past mistakes, the common ones, and those of similar projects. |
| `devloop.py rooms run <command>` | Run it with this folder's own ports, names and temp folder. `rooms set` adds settings such as a database address. |
| `devloop.py ready [product \| research \| split <folder> \| merge <project>]` | What is missing before others can use the project, as requests for an agent. |
| `devloop.py safemerge [--land] <branch> <test command>` | Test a branch combined with the newest `main` before `main` moves. |
| `devloop.py worktrees [status \| conflicts \| clean [--apply]]` | Which git worktrees can go without losing anything, and which will conflict. |
| `devloop.py tidy [status \| trim <file>]` | Notes grown too long and backup clutter. `trim` shortens a note and archives the rest word for word. |
| `devloop.py pause \| unpause \| flags` | Owner-only standing flags with scope and optional expiry. |
| `devloop.py agents \| handoffs \| services \| tick \| brief \| receipts \| learn \| slots \| queue \| launch` | Direct access to each core helper tool. |
| `devloop.py inbox [--grouped] [--json] \| ps \| usage \| away \| back` | Extension commands (available only where `orchestration-ext` is enabled). |

## What is checked automatically

Instructions alone can be skipped deep into a long session, so critical rules also have code checks:

| Rule | Enforced by |
|---|---|
| No accidental hand commits/pushes in queued repos (or anywhere when `block_hand_pushes` is true) | `hooks.py bash-guard` and `gitguard.py` (git hooks) |
| No skipping git hooks (`--no-verify`, `core.hooksPath`) | `hooks.py bash-guard` |
| A task's own check passes before it is done (`verify`) | `taskgraph.py done` |
| A change of four or more code files names the line that handles each past mistake shown at claim, and another agent agrees | `taskgraph.py done`, `answer`, `checked` |
| A second agent in the same folder gets a folder of its own | `taskgraph.py claim` |
| A server whose port is taken starts in its folder's own room | `hooks.py bash-guard` |
| Heavy commands use the queue when memory is short or jobs wait | `hooks.py bash-guard`, with `jobs` on |
| Lints written with a pattern are checked on each edit; those marked `Blocks done` stop `done` | `autolint.py`, `lessons.py` |
| No shell heredocs with backslashes that get silently mangled; the text is saved, with the command to run | `hooks.py bash-guard` |
| Minimal docstrings and comments, with `short_comments` on | `hooks.py comment-check` |
| Four recorded mistakes (bare `bash`/`python`, loose config defaults, scripts that hide a failed step, edits to pinned files) are pointed out as the code is written | `autolint.py`, in the same hook |
| Sessions do not exit silently while holding or ignoring ready work (unless paused or stating `Stopping: <reason>`) | `hooks.py stop` |
| Repeated identical failing calls trigger a warning after 3 tries | `hooks.py stuck` |
| Context compaction saves a task/status snapshot first | `hooks.py pre-compact` |
| Review, cleanup, and final-review steps leave blob-hash receipts | `receipts.py` |
| Skills, manifests, and shared notes stay in sync | `skillcheck.py`, `pack.py --check`, `memlint.py` |

These guards catch honest mistakes, not deliberate bypasses.

## Repository layout

| Path | Contents |
|---|---|
| `core/` | Core Markdown skills (`devloop`, `review-round`, `orchestration`, `gate`, `handoff`, `pr`, `explain`). |
| `modules/` | Optional add-on skills (`jobs`, `commit-queue`). |
| `extensions/orchestration-ext/` | Opt-in multi-project extension (skill, tools, tests, control-flow doc). |
| `extensions/devloop-research/` | Opt-in hypothesis review loop (skill, tools, tests). |
| `extensions/evidence-ext/` | Opt-in proof-before-done extension (skill, tools, tests). |
| `standalone/` | One folder per part that installs alone (`job-queue`, `task-board`, `safe-merge`, `worktree-care`, `rooms`, `ready-check`). |
| `tools/` | Standard-library Python CLI tools and unit tests (`test_*.py`). |
| `lints/` | 91 starter lessons (code and architecture) copied only into an empty notes folder. |
| `studies/` | Pre-registered evaluations testing `agentroof`'s own claims. |
| `.claude-plugin/`, `.codex-plugin/`, `.agents/` | Generated plugin manifests (`python tools/pack.py`). |
| `ALWAYS.md`, `OPTIONAL.md` | Short rules written as a marked block into your tool's global instructions file: those everybody gets, and those you turn on. |
| `LOCAL.example.md` | Template for your gitignored machine-specific `LOCAL.md`. |

## Not included

- **A commit timer** (`commitq.py`) — skip `commit-queue`, or point it at your own scheduler.
- **`untangle-codebase`** ([caldoai/skills](https://github.com/caldoai/skills), MIT) — install separately or swap in your own cleanup skill.
- **The `ponytail` minimalism rules** ([DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail), MIT) — install separately as a plugin or point `LOCAL.md` at its `SKILL.md`.
- **Personal memory/decision history** — only the generic starter set in `lints/` is shipped.
