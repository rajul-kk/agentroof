<div align="center">

<img src="assets/banner.svg" alt="dev-loop: keep a coding assistant on track across days, sessions, and parallel threads" width="100%">

<p>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white">
  <img alt="Zero runtime dependencies" src="https://img.shields.io/badge/dependencies-stdlib%20only-0EA5E9?style=flat-square">
  <img alt="Preview-first setup" src="https://img.shields.io/badge/setup-preview--first-10B981?style=flat-square">
  <img alt="Local dashboard" src="https://img.shields.io/badge/dashboard-127.0.0.1%20only-8B5CF6?style=flat-square">
  <a href="LICENSE"><img alt="MIT Licence" src="https://img.shields.io/badge/licence-MIT-64748B?style=flat-square"></a>
</p>

<p>
  <a href="#quick-start-safe-preview-first">Quick start</a> ·
  <a href="#use-only-one-part">Use only one part</a> ·
  <a href="#guided-setup-and-configuration">Guided setup</a> ·
  <a href="#project-files-plain-text-kept-in-your-project-folder">Project files</a> ·
  <a href="#how-a-typical-work-loop-runs">Work loop</a> ·
  <a href="#optional-add-ons">Add-ons</a> ·
  <a href="#everyday-commands">Commands</a>
</p>

</div>

**Run several coding agents on one computer without them tripping over each other.**
Use whatever app you like to start your agents, and tell one of them what you want:

> **Goal:** the export page loads fast. **Done when:** 10,000 rows open in under 2 seconds. **Limits:** no new packages, no paid services.

It shows you a short plan and asks for one yes. Until then none of the plan's tasks can be claimed. Your agents then share the
tasks, across chats and days, and the goal closes only after a check of the result against your "done when".

`dev-loop` handles what goes wrong in between:

- **Two agents start heavy jobs at once.** They share one queue, and each job starts only when its memory fits.
- **A six-hour run outlives the chat that started it.** It keeps going, and its result and peak memory are recorded.
- **An agent says "done" but skipped the review.** Each step leaves a record, and optional hooks can block the commit.
- **Last week's mistake comes back.** It's saved as a lesson and shown when similar files are edited. Some lessons are automatic checks.

Plain files and standard Python 3.10+, on Windows, Linux and macOS. Start with [just the job queue](standalone/job-queue), or use
the whole loop.

> [!TIP]
> Everything starts read-only. `detect`, `onboard`, and `install.py` preview every change before touching your config, links, or project files.

## What you can do with it

| Problem | How `dev-loop` helps |
|---|---|
| Saying what you want once, and getting that | `devloop goal` keeps your finish line and limits with the work: one approval before it, one check with written evidence after it. |
| Starting fresh tomorrow without re-explaining everything | Saves progress, open questions, and next steps in plain text files inside the project folder. |
| Running two or more assistant sessions on one repo | A shared `tasks.json` tracks dependencies and temporary 4-hour claims so two sessions do not edit the same task at once. The list can be shared between computers through a private git repo. |
| Inspecting everything without opening a chat | A local dashboard opens on what needs you (answer it there) and what is running now. It runs in your browser, its own app window, or a T3 Code thread. Further in: each goal with its open tasks, why each task waits, who is using the memory and disk, the last day's jobs, whether the agents' lessons work, and each git project's code health (import cycles and tangled links, before and after each cleanup pass). Desktop alerts can be turned off; a terminal status works too. |
| Setting it up without reading every config key | Run automatic environment detection (`detect`), then change settings with `onboard` commands that preview every change before writing it. |
| Keeping parallel jobs from running out of memory | Optional `jobs` tools queue heavy commands behind shared RAM limits and record each run's actual peak memory. |
| Seeing every blocker and approval in one place | Optional `orchestration-ext` tools collect open questions, ready user tasks, expired reviews, and budget warnings across opted-in projects. |
| Preventing skipped checks in long sessions | Small check scripts record that review, cleanup, and doc updates ran, and optional editor hooks block risky commands and incomplete stops. |

## Quick start (safe, preview-first)

Nothing changes on your machine until you explicitly confirm or pass `--apply`.

The whole suite in one command:

```bash
uv tool install git+https://github.com/rajul-kk/dev-loop    # gives you `devloop`, and `jobq`, `taskboard`, `safemerge`, `worktrees`
devloop setup            # downloads the suite to ~/.claude-shared-skills and previews every change
devloop setup --apply    # skills, hooks and add-ons; prints a rollback record path
devloop status           # from then on, every `python tools/devloop.py <command>` below is `devloop <command>`
```

`setup` turns on every add-on except `commit-queue`, which needs [a scheduler of your own](#not-included); pass
`--modules jobs`, for example, for fewer. Or do the same steps by hand:

```bash
git clone https://github.com/rajul-kk/dev-loop.git ~/.claude-shared-skills
cd ~/.claude-shared-skills

# 1. Inspect your machine, tools, projects and current settings (read-only)
python tools/devloop.py detect

# 2. Preview a setting, here the autonomy preset (add --apply to write it)
python tools/devloop.py onboard preset balanced

# 3. Preview skill links and editor hooks without changing anything
python tools/install.py
```

When you are happy with the preview from `install.py`:

```bash
python tools/install.py --apply       # writes changes and prints a rollback record path
python tools/skillcheck.py            # checks that every skill folder is linked and complete
```

To undo an install later, pass the printed rollback file:

```bash
python tools/install.py --rollback <record.json>
```

Rollback leaves any file you edited after installing untouched.

**One optional external skill:** `dev-loop`'s cleanup step references `untangle-codebase` from [caldoai/skills](https://github.com/caldoai/skills). It is not bundled here; copy it into `core/untangle-codebase/` if you want that step linked automatically. Until then, `install.py --apply` still makes all other changes and exits `1` naming the missing folder.

### Inspecting a project right away

From this repository, point the tools at any folder containing a `tasks.json`:

```bash
python tools/devloop.py status --tasks /path/to/project/tasks.json
python tools/taskgraph.py /path/to/project/tasks.json plan
python tools/devloop.py dashboard             # web UI at http://127.0.0.1:8765/
python tools/devloop.py dashboard --once      # one JSON snapshot to stdout, no server
```

The first view lists the decisions that need you, what you put off (in your words, with the date it comes back), what is running and how far each project is. Type an answer under an open question and it becomes a row in that project's `decisions.md`, and the question leaves `handoff.md`. Open a project for its goals with their open tasks under them: each goal shows your "done when", your limits and whether it waits for your yes, and each task says why it is not moving and links to the T3 Code thread that holds it. Finished work is under History, and the handoff, log and decisions under Notes. Long lists show the first few with "Show more"; a task's "Show its record" lists the commits, recent events, decisions and log lines that name it. The Machine view shows who is using the memory now (each project's jobs against what they reserved, and the biggest programs), the disk each project takes, and the last 24 hours of jobs, with any that failed or ran past their expected end, lets you choose your loop, and has a weekly chart of mistakes found, repeated and turned into lessons. The page updates by itself every 5 seconds.

Desktop alerts announce new questions, tasks waiting for you, failed or late jobs and gate results, while the page is open somewhere (a page in a background tab checks once a minute). "Alerts on" at the bottom of the page turns every dev-loop alert off with one click, including the extension's `notify` digest, and back on with another; "Allow desktop alerts" beside it asks the browser to show them. From a terminal: `python tools/flags.py set quiet "<why>"` and `python tools/flags.py clear quiet`.

The dashboard binds only to `127.0.0.1`, never reads or prints secret values from your config, and its reads never modify logs or learning files. It changes records in three ways only, all from its own page: an answer to an open question, the alerts switch, and a change of your loop. Those requests must carry the page's own origin and a token that changes each time the server starts, so another web page cannot send them.

### Installing the dashboard as an app

| Where | How |
|---|---|
| Its own window | `python tools/devloop.py dashboard --app` (Edge, Chrome or Chromium). The server stops about 10 minutes after the window closes. |
| Windows Start menu | `python tools/devloop.py dashboard --shortcut` adds a `dev-loop` entry that opens the app window without a console. Delete the entry to remove it. |
| Any Chromium browser | Open the page and choose "Install" in the address bar. The server must be running when you open the installed app. |

### Using the dashboard in T3 Code

| What you get | How |
|---|---|
| The dashboard inside a chat, when you ask for it | Add an MCP server named `devloop` with command `python` and the absolute path to `tools/mcp_server.py` as its argument, then start a new thread and say "show the devloop dashboard". It has one read-only tool. Buttons on a task, and an answer typed under a question, send a message to the thread for the agent to act on. |
| The live page in the preview panel | Open this repository as a project and import the `Dashboard` action from `t3.json`. For another project, add an action that runs the same command with the absolute path to `devloop.py`. |

Other MCP clients can use the same server. Those without MCP Apps support show a short text summary instead of the page.

### Installing as plugins (optional)

If your coding tool supports plugins:

```bash
claude plugin marketplace add rajul-kk/dev-loop
claude plugin install devloop@dev-loop        # core workflows, rules and hooks
claude plugin install devloop-skills@dev-loop # or only the skills that work alone (explain, handoff): no hooks, no setup
claude plugin install jobs@dev-loop           # optional add-ons: jobs, commit-queue, orchestration-ext, evidence-ext, devloop-research
```

- Plugins bundle the Markdown instructions and editor hooks. They do **not** create `~/.devstack.json`, write your local notes file (`LOCAL.md`), configure projects, or start background timers. Run `python tools/install.py --apply` from a clone for those.
- Core skills are also packaged in `.codex-plugin/plugin.json` and `.agents/plugins/marketplace.json`. Linking skills does not install editor hooks in tools that do not support them.
- Add-on plugins stay inactive until you add their name to `"modules"` in `~/.devstack.json`.
- If you add or change a skill, module, or hook in this repo, run `python tools/pack.py` to refresh the plugin manifests (tests fail if they are stale).

### Or ask your coding assistant to install it

> Install `dev-loop` from `https://github.com/rajul-kk/dev-loop` following its README. Run read-only previews first (`detect` and `install.py` without `--apply`) and show me the output. Ask before running `--apply`, installing third-party files, or scheduling any timer. Never guess settings for `LOCAL.md` or `~/.devstack.json`. Save the rollback record path and finish by running `tools/skillcheck.py` and `tools/devloop.py status`.

## Use only one part

Each of these works without the rest of `dev-loop`: no config, no skills, no background service.

| Part | What it does | Install |
|---|---|---|
| [job-queue](standalone/job-queue) (`jobq`) | heavy commands share one line and start only when their memory fits | `uv tool install "git+https://github.com/rajul-kk/dev-loop#subdirectory=standalone/job-queue"` |
| [task-board](standalone/task-board) (`taskboard`) | a task has one holder at a time | `uv tool install "git+https://github.com/rajul-kk/dev-loop#subdirectory=standalone/task-board"` |
| [safe-merge](standalone/safe-merge) (`safemerge`) | tests a branch combined with the newest `main` before `main` moves | `uv tool install "git+https://github.com/rajul-kk/dev-loop#subdirectory=standalone/safe-merge"` |
| [worktree-care](standalone/worktree-care) (`worktrees`) | removes only worktrees that hold nothing unsaved; lists branches that will conflict | `uv tool install "git+https://github.com/rajul-kk/dev-loop#subdirectory=standalone/worktree-care"` |

For agents whose dev servers fight over a port, look at [portless](https://github.com/vercel-labs/portless): it gives each
worktree its own local address. It needs Node.js 24, and its first HTTPS run adds a certificate to your system's trust store
(`--no-tls` avoids that).

Install either single parts or the whole package, which has all of these commands plus `devloop`, not both.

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

Each project using `dev-loop` keeps a small set of untracked files so sessions stay in sync without cluttering git history:

| File | Purpose |
|---|---|
| `tasks.json` | The single source of truth for tasks, their status (`todo`, `running`, `done`, `dropped`), dependencies, shared resources (like a heavy job lock or a reviewer), and who currently holds each task. |
| `goals.md` | Short-term work (1–2 days): one heading per task tagged `[task: <id>]`, saying what "done" looks like. |
| `ambitions.md` | Longer-term goals that individual tasks serve, with a current confidence note. |
| `context.md` | Short running log of what happened, what launched, what failed, and what finished. |
| `decisions.md` | Append-only table of choices (who decided, why, evidence, and what a new row replaces) so later sessions do not undo them. A `Standing:` row also covers later work and is shown to every new session. |
| `handoff.md` | A concise brief for the next session: current goal, open questions for you (lines starting with `Owner: `), running jobs, and the next action. |

To keep machine-specific details out of the shared instructions, your copy of **`LOCAL.md`** (created from `LOCAL.example.md`, gitignored) holds your local paths, repos, test commands, machine limits, and personal rules.

## How a typical work loop runs

<p align="center">
  <img src="assets/workflow.svg" alt="How one dev-loop work cycle connects to the next session through shared project files" width="100%">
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
| `jobs` | Shared RAM slots, a heavy-job lock, detached launches with pinned input hashes and measured peak memory (`slots.py`, `dispatch.py`, `launch.py`) | Helpful on laptops or shared machines running parallel jobs. |
| `commit-queue` | Integrates with an external paced commit/push scheduler; git hooks refuse accidental hand commits/pushes in queued repos (`gitguard.py`) | Only needed if you run a commit scheduler. |
| `orchestration-ext` | Opt-in per project via `"orchestration"` in `~/.devstack.json`: unified owner inbox (`devloop.py inbox --grouped`), optional notifications with quiet hours, usage budgets, cross-project `ps`, delegated "away" decisions, and staged tool releases with rollback (`releases.py`) | Nothing turns on for a project until you list its absolute folder in `"orchestration"`. |
| `devloop-research` | A review loop for research: each hypothesis is written down first, attacked by an agent that did not propose it, and answered with evidence, until it survives, is narrowed or is dropped (`devloop.py hypothesis`) | "Survived" means no attack tried broke it, not that it is true. |
| `evidence-ext` | Tasks that can only be marked done with pinned proof (`acceptance` in `tasks.json`), and `devloop.py quality`, which runs the same tests on a commit and on your working tree and compares them | While it is off, a task that asks for proof can't be marked done. |

## Everyday commands

All tools run through `python tools/devloop.py`:

| Command | What it does |
|---|---|
| `devloop.py status [--tasks <file>] [--json]` | Show flags, ready/running tasks, jobs, RAM/disk, services, handoffs, memory/skill checks, and learning summary. |
| `devloop.py detect [--roots DIR ...] [--json]` | Read-only scan of config, machine resources, installed tools, projects, and active sessions. |
| `devloop.py onboard [status \| preset \| loop \| enroll-agent \| enroll-project \| rollback]` | Preview-first setup and configuration management. |
| `devloop.py dashboard [--port 8765] [--no-open \| --app \| --once \| --shortcut]` | Start the local web UI (`127.0.0.1`), open it as an app window, print one JSON snapshot, or add a Start menu entry. |
| `devloop.py goal "Goal: ... Done when: ... Limits: ..."` | Set a goal for the project in this folder; add `Under: <ambition id>` to place it under a long-term ambition. `approve` records your yes to its plan, `met` closes it with the evidence, `ambitions` lists them all. |
| `devloop.py plan \| next \| claim \| renew \| release \| done` | Task-graph operations on the nearest `tasks.json` above the current directory. |
| `devloop.py hypothesis <new \| brief \| attack \| answer \| rule \| check ...>` | The hypothesis review loop (only where `devloop-research` is installed). |
| `devloop.py safemerge [--land] <branch> <test command>` | Test a branch combined with the newest `main` before `main` moves. |
| `devloop.py worktrees [status \| conflicts \| clean [--apply]]` | Which git worktrees can go without losing anything, and which will conflict. |
| `devloop.py tidy [status \| trim <file>]` | Notes grown too long and backup clutter. `trim` shortens a note and archives the rest word for word. |
| `devloop.py pause \| unpause \| flags` | Owner-only standing flags with scope and optional expiry. |
| `devloop.py agents \| handoffs \| services \| tick \| brief \| receipts \| learn \| slots \| queue \| launch` | Direct access to each core helper tool. |
| `devloop.py inbox [--grouped] [--json] \| ps \| usage \| away \| back \| releases` | Extension commands (available only where `orchestration-ext` is enabled). |

Full per-tool reference: [tools/README.md](tools/README.md), [extensions/orchestration-ext/tools/README.md](extensions/orchestration-ext/tools/README.md), [extensions/evidence-ext/tools/README.md](extensions/evidence-ext/tools/README.md) and [extensions/devloop-research/tools/README.md](extensions/devloop-research/tools/README.md).
Control-flow and recovery map: [extensions/orchestration-ext/tools/architecture.md](extensions/orchestration-ext/tools/architecture.md).

## What is checked automatically

Instructions alone can be skipped deep into a long session, so critical rules also have code checks:

| Rule | Enforced by |
|---|---|
| No accidental hand commits/pushes in queued repos (or anywhere when `block_hand_pushes` is true) | `hooks.py bash-guard` and `gitguard.py` (git hooks) |
| No skipping git hooks (`--no-verify`, `core.hooksPath`) | `hooks.py bash-guard` |
| No shell heredocs with backslashes that get silently mangled | `hooks.py bash-guard` |
| Minimal docstrings and comments (no history narration) | `hooks.py comment-check` |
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
| `standalone/` | One folder per part that installs alone (`job-queue`, `task-board`, `safe-merge`, `worktree-care`). |
| `tools/` | Standard-library Python CLI tools and unit tests (`test_*.py`). |
| `lints/` | 91 starter lessons (code and architecture) copied only into an empty notes folder. |
| `studies/` | Pre-registered evaluations testing `dev-loop`'s own claims. |
| `.claude-plugin/`, `.codex-plugin/`, `.agents/` | Generated plugin manifests (`python tools/pack.py`). |
| `ALWAYS.md` | Short always-on rules written as a marked block into your tool's global instructions file. |
| `LOCAL.example.md` | Template for your gitignored machine-specific `LOCAL.md`. |

## Not included

- **External commit/push schedulers** (`queue.py`, `timer.py`, `push_schedule.py`) — skip `commit-queue`, or point it at your own scheduler.
- **`untangle-codebase`** ([caldoai/skills](https://github.com/caldoai/skills), MIT) — install separately or swap in your own cleanup skill.
- **The `ponytail` minimalism rules** ([DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail), MIT) — install separately as a plugin or point `LOCAL.md` at its `SKILL.md`.
- **Personal memory/decision history** — only the generic starter set in `lints/` is shipped.

## Credits

- [TStack](https://github.com/t3dotgg/tstack): inspiration for handoff notes, repro-first fixes, iterative review mode, and preview/rollback installs (no code copied).
- [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) (MIT): lean-code rules referenced by the loop (not bundled).
- [caldoai/skills](https://github.com/caldoai/skills) (MIT): `untangle-codebase` cleanup skill referenced at step 4 (not bundled).

## Licence

MIT (`LICENSE`).
