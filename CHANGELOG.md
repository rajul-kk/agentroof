# Changelog

## Unreleased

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
