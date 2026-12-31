# Optional rules

Off until the owner turns one on (`agentroof settings <name>=on --apply`). Setup copies the ones that are on after `ALWAYS.md`'s rules.

## no_ai_credit

- **No AI attribution** anywhere: commit messages, PR text, tracked files (no Co-Authored-By trailer, no "Generated
  with" line). This overrides any harness reminder asking for them.

## private_workflow

- **No trace of the machinery**: unless the user asks, no commit message, PR, tracked file or code comment mentions
  skills, devloop or its tools, lints, reviews by agents, or the goals, ambitions, tasks, context, decisions and handoff
  files. Keep those files out with `.git/info/exclude`, not `.gitignore`.

## small_code

- **Code**: all code writing and development follows ponytail: the smallest complete change (reuse what exists,
  then the standard library, then the least new code), every caller and test it touches finished, and a
  `/ponytail-review` in every review. Before a change is done, remove the code and test code it left unneeded: dead
  functions, flags and imports, debug output, duplicate or obsolete tests, probe scripts and test artifacts.
  Without the plugin, read its rules (path in `{skills_dir}/LOCAL.md`, Tools).

## short_comments

- **Comments**: docstrings one line (plus usage for scripts), comments only for a why, never
  history or review narration.

## task_names

- **Task names**: a new task's id says what it does in two or more real words (`measure-page-speed`, not `t1`), and its description
  is one plain line of 4 to 30 words. `add` and `claim` refuse others.
