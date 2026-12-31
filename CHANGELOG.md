# Changelog

## 0.3.0

- **New name:** the project is now `agentroof`. The `devloop` command and "use devloop" still work, and the old address forwards.
- **Checks per task:** `agentroof verify <task> <command>`: the command must pass before the task counts as done.
- **Heavy commands** go to the job queue when memory is short or jobs are waiting.
- **Lessons per project,** in categories, with a common list and imports from similar projects. A lesson can check itself through a pattern,
  block a task, or be asked about when a large change is finished.
- **Lessons name code:** a new one must show the call, setting, command or file it is about. The page shows which share of review findings was a known mistake.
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
