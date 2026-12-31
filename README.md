<div align="center">

<img src="assets/banner.svg" alt="dev-loop" width="100%">

**Manage your coding agents on one computer, across all your projects and accounts.**

[Start](#start) · [Let your agent set it up](#let-your-agent-set-it-up) · [Everyday use](#everyday-use) · [Use one part](#use-only-one-part) · [Develop](#develop) · [Guide](tools/docs/guide.md)

</div>

Keep using the apps you like to run your agents: Claude Code, Codex, T3 Code, Orca or a plain terminal. `dev-loop` works underneath
them. It gives every agent the same task lists, job queue and notes, and gives you one page that shows what needs you.

| When you run several agents | What `dev-loop` does |
|---|---|
| You lose track of who is doing what | One page lists every project: waiting on you, in review, in progress, to do. |
| Two agents pick up the same task | A task has one holder at a time, whichever app or account the agent uses. |
| Heavy commands run out of memory | They share one queue, and each starts when its memory fits. |
| A long job dies with its chat | Queued jobs keep running, and their result and peak memory are saved. |
| Tomorrow's chat starts from zero | Goals, decisions and next steps are plain files in the project folder. |
| "Done" isn't what you asked for | You set the finish line. A goal closes only after a final check records what shows it is met. |
| The same mistake comes back | It is saved as a lesson and shown when similar files are edited. |

It needs only Python 3.10+ and git, and runs on Windows, Linux and macOS. Everything stays on your computer.

![The dashboard: tasks from two projects, grouped by what needs you](assets/dashboard.png)

## Start

```bash
uv tool install git+https://github.com/rajul-kk/dev-loop
devloop setup            # preview: lists every file it would add or change
devloop setup --apply    # do it, and print how to undo it
```

Setup adds the skills and hooks to every Claude Code account folder it finds (`~/.claude`, `~/.claude-work`, ...). They then share one
set of tasks, notes and lessons. For Codex and other tools, see the [guide](tools/docs/guide.md#more-than-one-account-or-tool).

Then open a project in your agent, start a new chat and say:

> Use devloop. **Goal:** the export page loads fast. **Done when:** 10,000 rows open in under 2 seconds. **Limits:** no new packages.

The agent shows you a short plan and waits for your yes. Then follow along:

```bash
devloop dashboard        # every project, at http://127.0.0.1:8765
```

To undo the install: `devloop setup --rollback <the record it printed>`.

## Let your agent set it up

Paste this into your agent:

> Install dev-loop from https://github.com/rajul-kk/dev-loop by following its README. Run `devloop setup` first and show me what it would
> change. Wait for my yes before `devloop setup --apply`. Don't schedule anything or install anything else without asking. Then run
> `devloop status`, tell me the rollback command, and ask me for my first goal.

## Everyday use

Mostly you talk to your agent and look at the dashboard. From a terminal:

| Command | What it does |
|---|---|
| `devloop status` | This project's tasks, plus jobs, memory and disk |
| `devloop dashboard` | The page above; `--app` opens it in its own window |
| `devloop goal "Goal: ... Done when: ..."` | Set a goal without opening a chat |
| `devloop pause --here` / `unpause --here` | Ask this project's agents to finish their step and stop |
| `jobq run --gb 4 <command>` | Queue a heavy command until 4 GB is free |
| `devloop worktrees` | Which git worktrees can go without losing work |
| `devloop safemerge <branch> <test command>` | Test a branch together with the newest `main` |

Each project keeps its records in plain files: `tasks.json` (who does what), `goals.md`, `context.md` (the log), `decisions.md`
and `handoff.md` (the brief for the next chat).

## Good to know

- **It is not an app for running agents.** It doesn't switch accounts or get around usage limits.
- **The queue only manages what goes through it.** Setup tells your agents to use it, but nothing forces them.
- **A finish line is as good as you make it.** Name a command or a number that can be checked.
- **It is new.** Its author uses it daily, but there is no proof yet that it makes projects faster. [Studies so far](studies/README.md).

## Add-ons

Setup installs the core and the job queue. `devloop setup --all --apply` adds the rest:

| Add-on | For |
|---|---|
| `orchestration-ext` | One inbox over all projects, notifications, usage budgets, rules for when you are away |
| `evidence-ext` | Tasks that close only with proof that can be checked again |
| `devloop-research` | Research ideas that another agent must try to break first |

`--all` leaves out `commit-queue`, which needs a scheduler of your own.

## Use only one part

These need no setup. Install one with
`uv tool install "git+https://github.com/rajul-kk/dev-loop#subdirectory=standalone/<part>"`.

| Part | Command | What it does |
|---|---|---|
| [job-queue](standalone/job-queue) | `jobq` | Heavy commands wait until their memory fits |
| [task-board](standalone/task-board) | `taskboard` | One holder per task |
| [safe-merge](standalone/safe-merge) | `safemerge` | Tests a branch with the newest `main` first |
| [worktree-care](standalone/worktree-care) | `worktrees` | Removes only worktrees that hold nothing unsaved |

## Develop

```bash
git clone https://github.com/rajul-kk/dev-loop && cd dev-loop
pip install pytest
python -m pytest -q tools                       # the main tests
python -m pytest -q extensions/<name>/tools     # each add-on's tests
python tools/pack.py                            # after changing a skill, hook or add-on
```

Agents' instructions are in `core/`, `modules/` and `extensions/`; the Python commands and [their manual](tools/README.md) are in `tools/`. Use only
the standard library, and add a test with each change. See also the [guide](tools/docs/guide.md) (settings, plugins, what is enforced)
and the [changelog](CHANGELOG.md).

## Credits and licence

Ideas from [TStack](https://github.com/t3dotgg/tstack). The loop works best with two skills by others, installed separately:
[ponytail](https://github.com/DietrichGebert/ponytail) and [untangle-codebase](https://github.com/caldoai/skills). [MIT](LICENSE).
