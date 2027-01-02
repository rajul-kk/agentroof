# Changelog

## Unreleased

- **Threads page:** the dashboard lists the agent threads of the last 24 hours: what each works on, whether it needs you, and what it cost.
- **One task id everywhere:** jobs, reviews, hand-offs and queued commits carry the task they were for, taken from the one the session holds.
- **`plan.md`:** `agentroof page` writes a readable plan from `tasks.json` and keeps it in step; `agentroof note <task> "<text>"` adds detail to it.
- **House rules are checked:** with `no_ai_credit` or `private_workflow` on, a commit or pull request that breaks them is refused. New:
  `reviewed_commits`, off by default, makes the commit queue refuse code with no review on record.
- **The commit queue comes with its code:** `modules/commit-queue/tools/commitq.py` queues and lands commits; you no longer write your own.
- **Lessons that were never used** in 14 days are listed by `memlint.py prune`, to be turned into a check, merged or retired.
- **Testing a change to agentroof:** `python tools/selftest.py` runs every test, and an edit to the installed copy itself gets a warning.
- `loop.py status` reads the log once and does its disk work side by side: about 40% faster here.
- Hooks start without Python's extra packages: about 30 to 40 ms less for each hook. Run `agentroof setup` again to get it.
- The checks on a command and an edit load only what it needs: about 30 ms less for each command and 50 ms less for each edit.
- **Lessons are asked of the right task:** only about files changed since it was claimed, not everything uncommitted in the folder. Two tasks at work in
  one folder can leave a file to each other with `taskgraph.py <tasks.json> theirs <id> <other task> <files>`.
- A job started without `--min` is expected to take as long as its past runs did, not 30 minutes.
- `next` and the status block list the free tasks that hold up the most other tasks first.
- Fixed: a path like `./a.py` no longer jams the commit queue or hides a review on record, a commit text kept in a file is checked too, and a character the
  terminal lacks no longer stops a command.
- Removed: `releases` (staged copies of the tools; `safemerge --land` with the test run does the job). `dispatch.py` is part of `slots.py`, and
  `with_slot.sh` uses `launch.py`.

## 0.3.1 (2027-01-01)

- **What a task cost:** each task, and each ambition, shows the tokens it used at list price, beside the time. Claude Code only; tasks held at once share it.
- **What moves a task:** one in progress says whether a job runs, a job waits for memory, an agent works or its agent is quiet. `--task <id>` on a job says which
  task it is for.
- Questions to you come in four kinds, not seven: pick one, approve, look at a result, or do it yourself. Approve covers a cost, going public and any other
  yes or no. Questions asked with the old names still work.

## 0.3.0 (2027-01-01)

- **Your rules stay yours:** how agents write code, comments, task names and commits is now up to you, and off until you choose it. They were on for
  everybody before.
- **Ambitions and tasks:** an ambition is what you want, in rough words, numbered `a1` upwards in each project. Agents write, order and close the tasks under it
  (`add --for --after --check`, `met`). They add ambitions only when you ask, or with `agent_ambitions=on`.
- **Questions to you are sorted:** pick one, yes or no, a cost, going public, look at a result, do it yourself, or tell the agent something. Most carry a
  recommendation, and you answer on the page with a button or in your own words.
- **`agentroof settings`:** switches for the checks, the queue and those house rules, for every project or one. Also on the dashboard.
- **Queue:** short jobs may pass long ones for a while (`queue_order`), projects can have a priority, and a job that can't fit no longer holds up those that can.
- **A second agent in the same folder** gets a worktree of its own, so neither counts the other's changes.
- **Servers:** one whose port is taken is started with `rooms` instead.
- `ready split` and `ready merge` also find shared settings, tables, data files, ports and addresses.
- A shell command blocked for its backslashes is saved, ready to run.
- **Only the tool:** `agentroof setup --tools-only` adds nothing to your agents.
- **New name:** the project is now `agentroof`. The `devloop` command and "use devloop" still work, and the old address forwards.
- **Checks per task:** `agentroof verify <task> <command>`: the command must pass before the task counts as done.
- **Heavy commands** go to the job queue when memory is short or jobs are waiting.
- **Lessons per project,** in categories, with a common list and imports from similar projects. A lesson can check itself through a pattern,
  block a task, or be asked about when a large change is finished.
- **Lessons show code:** a new one needs the line that went wrong and the line to write instead. After a large change, the agent names the line it
  wrote that follows each lesson, and another agent checks those answers. The page shows which share of review findings was a known mistake.
- Fix buttons on the Code tab name the files and ask for the counts before and after.
- **`rooms`:** each folder and worktree gets its own ports, names, temp and cache folder.
- **`ready`:** what a product or research project lacks before others can use it, and what a split or a merge would touch.
- **Dashboard:** a Lessons view, "Ready for others?", and a fix button on failed checks and jobs.

- **First run:** `devloop setup` no longer ends in an error on a new computer. It installs the core and the job queue; `--all` adds the
  other add-ons. It finds every Claude Code account folder, and ends by saying what to do next.
- `devloop status` shows the project you are in, and a project appears on the dashboard as soon as it has a goal.
- **Dashboard:** tasks of all projects grouped as waiting on you, in review, in progress and to do; one line each, with who holds it and its
  pull requests; one search over every project; time spent on each goal; a button that hands a code problem to an agent.
- `devloop link <task> <address>` puts a pull request on a task.
- The dashboard inside a chat keeps working after an update.
- A shorter README. The detail moved to `tools/docs/guide.md`.

## 0.2.0 (2026-12-30)

- One command for the whole suite, and four parts that install alone: job queue, task board, safe merge and worktree care.
- Goals with a finish line, one approval and a final check.
