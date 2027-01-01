<div align="center">

<img src="assets/banner.svg" alt="agentroof" width="100%">

**Manage your coding agents on one computer, across all your projects and accounts.**

[Start](#start) · [Let your agent set it up](#let-your-agent-set-it-up) · [Everyday use](#everyday-use) · [Make it yours](#make-it-yours) · [Develop](#develop) · [Guide](tools/docs/guide.md)

</div>

Keep the apps you run agents in: Claude Code, Codex, T3 Code, Orca or a terminal. `agentroof` works underneath them.

| When you run several agents | What `agentroof` does |
|---|---|
| You lose track of who is doing what | One page lists every project and what waits on you |
| Two agents work on the same thing | A task has one holder, and a second agent gets its own folder |
| Heavy commands run out of memory | They share one queue, and each starts when its memory fits |
| Two projects want the same port or database | Each folder gets its own ports, names and temp folder |
| A long job dies with its chat | Queued jobs keep running, and their result is saved |
| Tomorrow's chat starts from zero | Goals, decisions and next steps are files in the project |
| The same mistake comes back | Each project keeps its lessons and asks about them before a large task is done |

![The dashboard: tasks from two projects, grouped by what needs you](assets/dashboard.png)

## Two names, one project

- **agentroof** is the tool: the commands and the dashboard. They work with any agent, or with none.
- **devloop** is an optional way of working for your agents. You say what you want, and they write and claim the tasks, review and test their
  work, and write down what they learned. You start it by saying "use devloop".

## Start

It needs Python 3.10+ and git, and runs on Windows, Linux and macOS. Nothing leaves your computer.

```bash
uv tool install git+https://github.com/rajul-kk/agentroof
agentroof setup --tools-only    # just the tool; or, to add devloop to your agents:
agentroof setup                 # preview: every file it would add or change
agentroof setup --apply         # do it, and print how to undo it
agentroof dashboard             # every project, at http://127.0.0.1:8765
```

Setup finds every Claude Code account folder. For Codex and others, see the [guide](tools/docs/guide.md#more-than-one-account-or-tool).

With devloop, open a project in your agent and say what you want. Rough is fine:

> Use devloop. Make the export page feel instant.

That is an **ambition**, numbered `a1`, `a2` and so on in each project. Your agents write, order and close the tasks under it. Add "Done when: ..." and "Limits: ..."
if you want to approve the plan first. What they need from you comes sorted: pick one, approve,
look at a result, or do it yourself. Most come with a recommendation.

## Let your agent set it up

Paste this into your agent:

> Install agentroof from https://github.com/rajul-kk/agentroof by following its README. Ask me whether I want only the tool or devloop too. Run
> `agentroof setup` first, show me what it would change, and wait for my yes before `--apply`. Don't schedule or install anything else
> without asking. Then tell me the rollback command, and ask me for my first goal.

## Everyday use

| Command | What it does |
|---|---|
| `agentroof status` | This project's tasks, plus jobs, memory and disk |
| `agentroof pause --here` | Agents here finish their step and stop, until `unpause --here` |
| `jobq run --gb 4 <command>` | Queue a heavy command until 4 GB is free |
| `rooms run <command>` | Run it with this folder's own ports and names |
| `worktrees` | Which git worktrees can go without losing work |
| `safemerge <branch> <test command>` | Test a branch together with the newest `main` |
| `ready product` | What is missing before others can use the project |

## Make it yours

`agentroof settings` lists every switch, and the dashboard has the same list. Add `--project .` to change one for this project only.

| You choose | For example |
|---|---|
| Checks | `second_look=off`: no second agent for the lessons |
| Whose jobs go first | `priority=high --project .` |
| The queue's order | `queue_order=mixed`, `arrival` or `shortest` |
| House rules, all off at first | `no_ai_credit=on`, `small_code=on`, `short_comments=on`, `reviewed_commits=on` |

Not up for change: one holder per task, no deleting unsaved work, a preview before setup, and no agent approving its own goal.

## Add-ons

`agentroof setup --all --apply` adds these to the core and the job queue:

| Add-on | For |
|---|---|
| `orchestration-ext` | One inbox over all projects, notifications, usage budgets, rules for when you are away |
| `evidence-ext` | Tasks that close only with proof that can be checked again |
| `devloop-research` | Research ideas that another agent must try to break first |

Want a single part and no setup? Each folder in [standalone](standalone) installs by itself: `job-queue`, `task-board`, `safe-merge`,
`worktree-care`, `rooms` and `ready-check`.

## Good to know

- It doesn't run agents, switch accounts or get around usage limits.
- The queue and `rooms` manage only what goes through them. In Claude Code, known heavy commands and clashing servers are sent there.

## Develop

```bash
git clone https://github.com/rajul-kk/agentroof && cd agentroof
pip install pytest
python tools/selftest.py                        # every test, away from your own queue and log
python tools/pack.py                            # after changing a skill, hook or add-on
```

The folder `agentroof setup` made is the copy your agents run. Change a git worktree of it, then `safemerge --land <branch> python tools/selftest.py`
moves that folder to the result only if every test passes. To undo one: `git revert -m 1 <merge>`.

Agents' instructions are in `core/`, `modules/` and `extensions/`; the commands and [their manual](tools/README.md) in `tools/`. Standard library
only, and a test with each change. [Changelog](CHANGELOG.md).

Ideas from [TStack](https://github.com/t3dotgg/tstack). devloop works best with [ponytail](https://github.com/DietrichGebert/ponytail) and
[untangle-codebase](https://github.com/caldoai/skills), installed separately. [MIT](LICENSE).
