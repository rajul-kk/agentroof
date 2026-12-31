<div align="center">

<img src="assets/banner.svg" alt="agentroof" width="100%">

**Manage your coding agents on one computer, across all your projects and accounts.**

[Start](#start) · [Let your agent set it up](#let-your-agent-set-it-up) · [Everyday use](#everyday-use) · [Use one part](#use-only-one-part) · [Develop](#develop) · [Guide](tools/docs/guide.md)

</div>

Keep the apps you run agents in: Claude Code, Codex, T3 Code, Orca or a terminal. `agentroof` works underneath them. Every agent gets
the same task lists, job queue and notes, and you get one page that shows what needs you.

| When you run several agents | What `agentroof` does |
|---|---|
| You lose track of who is doing what | One page lists every project and what waits on you. |
| Two agents pick up the same task | A task has one holder at a time, whichever app or account the agent uses. |
| Heavy commands run out of memory | They share one queue, and each starts when its memory fits. |
| A long job dies with its chat | Queued jobs keep running, and their result is saved. |
| Tomorrow's chat starts from zero | Goals, decisions and next steps are files in the project. |
| "Done" isn't what you asked for | You set the finish line, and a task can have a command that must pass first. |
| The same mistake comes back | Each project keeps its lessons. Agents see the likely ones first, and similar projects can share them. |
| Two projects want the same port or database | Each folder gets its own ports, names and temp folder. |

It needs Python 3.10+ and git, and runs on Windows, Linux and macOS. Nothing leaves your computer.

![The dashboard: tasks from two projects, grouped by what needs you](assets/dashboard.png)

## Start

```bash
uv tool install git+https://github.com/rajul-kk/agentroof
agentroof setup            # preview: lists every file it would add or change
agentroof setup --apply    # do it, and print how to undo it
```

Setup adds the skills and hooks to every Claude Code account folder it finds (`~/.claude`, `~/.claude-work`, ...). They then share
tasks, notes and lessons. For Codex and other tools, see the [guide](tools/docs/guide.md#more-than-one-account-or-tool).

Then open a project in your agent and say in a new chat:

> Use devloop. **Goal:** the export page loads fast. **Done when:** 10,000 rows open in under 2 seconds. **Limits:** no new packages.

The agent shows you a short plan and waits for your yes. Then follow along:

```bash
agentroof dashboard        # every project, at http://127.0.0.1:8765
```

To undo the install: `agentroof setup --rollback <the record it printed>`.

## Let your agent set it up

Paste this into your agent:

> Install agentroof from https://github.com/rajul-kk/agentroof by following its README. Run `agentroof setup` first and show me what it would
> change. Wait for my yes before `agentroof setup --apply`. Don't schedule anything or install anything else without asking. Then run
> `agentroof status`, tell me the rollback command, and ask me for my first goal.

## Everyday use

Mostly you talk to your agent. From a terminal:

| Command | What it does |
|---|---|
| `agentroof status` | This project's tasks, plus jobs, memory and disk |
| `agentroof goal "Goal: ... Done when: ..."` | Set a goal without opening a chat |
| `agentroof pause --here` | Agents here finish their step and stop, until `unpause --here` |
| `jobq run --gb 4 <command>` | Queue a heavy command until 4 GB is free |
| `agentroof rooms run <command>` | Run it with this folder's own ports and names |
| `agentroof ready product` | What is missing before others can use the project |
| `agentroof worktrees` | Which git worktrees can go without losing work |
| `agentroof safemerge <branch> <test command>` | Test a branch together with the newest `main` |

Records are plain files in each project: `tasks.json`, `goals.md`, `context.md` (the log), `decisions.md` and `handoff.md`.

## Good to know

- **It is not an app for running agents.** It doesn't switch accounts or get around usage limits.
- **The queue and `rooms` only manage what goes through them.** In Claude Code, known heavy commands are sent to the queue when memory is short.
- **A finish line is as good as you make it.** Name a command or a number.

## Add-ons

Setup installs the core and the job queue. `agentroof setup --all --apply` adds the rest:

| Add-on | For |
|---|---|
| `orchestration-ext` | One inbox over all projects, notifications, usage budgets, rules for when you are away |
| `evidence-ext` | Tasks that close only with proof that can be checked again |
| `devloop-research` | Research ideas that another agent must try to break first |

`--all` leaves out `commit-queue`, which needs a scheduler of your own.

## Use only one part

These need no setup. Install one with
`uv tool install "git+https://github.com/rajul-kk/agentroof#subdirectory=standalone/<part>"`.

| Part | Command | What it does |
|---|---|---|
| [job-queue](standalone/job-queue) | `jobq` | Heavy commands wait until their memory fits |
| [task-board](standalone/task-board) | `taskboard` | One holder per task |
| [safe-merge](standalone/safe-merge) | `safemerge` | Tests a branch with the newest `main` first |
| [worktree-care](standalone/worktree-care) | `worktrees` | Removes only worktrees that hold nothing unsaved |
| [rooms](standalone/rooms) | `rooms` | Own ports, names and temp folder per project folder |
| [ready-check](standalone/ready-check) | `ready` | What a project lacks before others can use it |

## Develop

```bash
git clone https://github.com/rajul-kk/agentroof && cd agentroof
pip install pytest
python -m pytest -q tools                       # the main tests
python -m pytest -q extensions/<name>/tools     # each add-on's tests
python tools/pack.py                            # after changing a skill, hook or add-on
```

Agents' instructions are in `core/`, `modules/` and `extensions/`; the commands and [their manual](tools/README.md) in `tools/`. Standard library
only, and a test with each change. See also the [guide](tools/docs/guide.md) and
the [changelog](CHANGELOG.md).

## Credits and licence

Ideas from [TStack](https://github.com/t3dotgg/tstack). The loop works best with two skills by others, installed separately:
[ponytail](https://github.com/DietrichGebert/ponytail) and [untangle-codebase](https://github.com/caldoai/skills). [MIT](LICENSE).
