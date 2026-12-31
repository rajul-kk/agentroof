# Checks: hooks, lints and proof that steps ran

The list of every tool is in [../README.md](../README.md).

## hooks.py and gitguard.py

| Hook | Does |
|---|---|
| `hooks.py session` | puts `loop.py status` into the session context |
| `hooks.py rules [part]` | plugin installs only: puts the always-on rules (`ALWAYS.md`, or `<part>/ALWAYS.md` for an add-on) into the session context, filled in with the configured `tools_dir` and `skills_dir` (`~/.devstack.json` first, else this copy's); notes an add-on that `modules` does not yet name, and a missing `LOCAL.md` |
| `hooks.py bash-guard` | denies a python/sed/perl/node/cat/tee heredoc whose body holds a backslash sequence that arrives changed (the Bash tool halves every `\\`, even under a quoted delimiter; an unquoted one also lets bash rewrite `\$`, `` \` `` and a line-ending backslash; a lone `\n` or `C:\Users` arrives intact), a hand `git commit`/`push` in a queued repo, and, with `block_hand_pushes`, any hand push, remote change or repo creation |
| `hooks.py bash-guard`, on a mangled heredoc | also saves the text as written to `scripts/` beside the event log (kept a day) and prints the same command reading that file. Not when bash was meant to fill in `$NAME` |
| `hooks.py bash-guard`, with the `rooms` setting | refuses a server command `heavy.py` knows (npm scripts are looked up in `package.json`) when the port it wants is taken, and prints the `rooms run` line |
| `hooks.py bash-guard`, with the `jobs` module on | also refuses a command that `heavy.py` knows as heavy (full test suites, container builds, large compiles) while under 4 GB is free or jobs are waiting, and prints the `jobq run` line to use instead. Otherwise it runs as usual |
| `hooks.py memory-check` | runs memlint after a write under a memory folder |
| `hooks.py comment-check` | after an Edit/Write of a code file: with the `short_comments` rule on, tells the agent to trim a docstring over 3 lines under a def or class (Python), a comment narrating history or reviews (dates, "changed from", "per the review"), or comment-only lines over a quarter of 15+ lines (lint L145); then reports what `autolint.py` finds in the lines written, and an import written there that closes a load-time loop (`separation.py`) |
| `hooks.py stop` | for a session that claimed or ended a task in the project's `tasks.json` (nearest one above `cwd`, else the config's `tasks`; claims end in the first 8 characters of the session id, `done` records `ended_by`): refuses the stop while it holds a live claim or an agent task is free (todo and ready, or running on an expired claim), naming them, unless the owner has paused everything or this project (a `pause` flag) or the last message has a `Stopping: <reason>` line; at most `stop_nudges` (8) nudges in a row without progress (a claim or `ended_by` change resets the count), kept under a lock in `stop-nudges.json` beside the event log; a session with a background task running (such as `eventlog.py wait`) may stop, since Claude Code wakes it when that task exits; each nudge, wait and reasoned stop is an event-log line |
| `hooks.py pre-compact` | for the same sessions: writes `handoff-auto-<session8>.md` beside `tasks.json` (held and free tasks, `handoff.md` age, the last three assistant messages from the transcript) and prints text Claude Code adds to the compaction prompt. It does not block: Claude Code compacts anyway once the context is too long. After compaction, `session` points the same session at `handoff.md` and its own snapshot |
| `hooks.py stuck` | on a failed tool call (`PostToolUseFailure`): counts identical calls (tool and input) per session in `stuck.json` beside the event log; on the 3rd failure, and every 3rd after, tells the agent not to rerun it unchanged; the 3rd opens a `stuck` incident in the learning log |
| `gitguard.py` pre-commit, pre-push | in an agent's shell only (an env marker from the config's `agent_env_markers`): commits only with the queue's private index (`GIT_INDEX_FILE`), pushes only for branch pairs in the repo's queue `plan.json` or the push scheduler's `branches.json` (the scheduler's `<sha>:<branch>` chunks included) |

A hook that hits an exception exits 0, so a broken hook never blocks work. `gitguard.py check` shows the
pre-commit decision for this shell and repo.

## receipts.py

A receipt is an event-log line with `job: "receipt"`, `event: <step>`, `repo` and `blobs: {path: git blob hash}`
(plus `skip: reason` when the owner skipped the step). Only receipts from the last `WINDOW_DAYS` (3) count. Each
path needs `review` and `untangle` receipts (any content) and a `last-review` receipt for the exact blob being
queued, so an edit after the last review is unreceipted; a skip counts for its step. A step the owner's loop turns
off (`stackconfig.loop_steps`: `review: off`, `untangle: false`, `last_review: false`) needs no receipt. The commit
queue warns on gaps. An `untangle` receipt (not a skip) also carries `graph: {before, after}`, the
`codegraph.counts` of the repo's Python files at `HEAD` and in the working tree (tracked and new), or
`graph: {error}` when there is no commit to compare with.

`receipts.py short "<why>" <paths>` is for a short-loop change (`core/devloop/SKILL.md`): one receipt that stands for
every step, for the exact content reviewed. After an edit the path needs a new one, or the full loop's receipts.

## lessons.py

Each project has its own list, `<memory folder>/lints/<project>.md`, beside `common.md`, which every project reads. The head of a list names
its `Folder:` and what it `Imports:`; the lints stand under `## <category>`: architecture, bugs, memory, speed, machine, research or upkeep.
`Also:` lists other names it goes by in the learning log, so its findings are counted together. All worktrees of a repo use the list of its main folder. A folder with no list of its own reads only the common one.

| Command | Does |
|---|---|
| `lessons.py list [category]`, `for <files>` | what this project reads; what fits these files best |
| `add <category> "<rule>" "<why>"` | adds to this project's list, with the next free id. Refused unless it shows the line that went wrong and the one to write instead (``Wrong: `...`. Right: `...`.``): an agent can't act on a general saying |
| `import <project>`, `unimport` | also read a similar project's list. It is read in place, not copied, and its own imports don't come along |
| `promote <id>` | moves a lint to the common list, once a second project has hit it |

How binding a lint is depends on how it is written:

| Kind | What happens |
|---|---|
| Automatic, with a pattern | ``**Pattern:** `*.py` `<regex>`; bad `...`; good `...` `` is checked on every line an agent writes. It only counts if it matches the bad example and not the good one |
| Automatic, blocking | a pattern lint that also says `Blocks done` stops `done` while an added line breaks it. `learn.py false <id> "<why>"` lifts it for a day |
| Asked | shown at `claim`, answered with a line of the change at `done` and checked by another agent, on a change of four or more code files (see [tasks.md](tasks.md)) |

## memlint.py

Finds INDEX.md lines that differ from an account's MEMORY.md copy (`--fix` rewrites those copies first), lint
ranges ("L1-Lnn", "A1-Ann") that don't match the lint files, repeated lint ids, and two memory files sharing a run of words. Links to unwritten memories are not errors.
`lints` prints the lint table; `next L|A` the next free id (retired ids stay taken); `prune [logs]` (default: the config's `lint_logs`) lists manual lints no log cites,
likely duplicates and tool-named lints without "Enforced by"; `retire` moves one to `lints-retired.md`.
`lints --for <files>` ranks lints by the words they share with the files, each weighted by how few lints use it, and
puts first any lint that names one of the files; it prints the top 15 with the shared words.
`shape` finds any lint over 120 words (its old text goes in the memory folder's `history/`) and any lint written in four
parts (`**Applies when:**`, `**Check:**`, `**Catches:**`, `**Not:**`) that lacks one, and lists the ones still in free
text. The plain check includes it, so it also runs after each memory edit and in the status block.
`checked <registration.md>` fails unless the file, or a `draft*.md` beside it, has a "Lints checked" part naming lints
that exist, with a reason for each. It can't tell a good reason from a poor one; the reviewer does.

## autolint.py and claimcheck.py

`autolint.py` runs in `hooks.py comment-check` after each edit, reporting only on lines the edit wrote, and as a
command on files or folders (exit 1 if anything is found). It gives advice; it blocks nothing.

| Lint | Flags | Misses |
|---|---|---|
| L143 | `subprocess` started with a literal `bash`, `python` or `python3` | a name built at run time, `shell=True` |
| L162 | `config.get(...) or {}` (or `[]`), where false, 0 and "" pass as absent | other validators |
| L72 | a shell script of two or more steps where nothing notices a failed one | a pipeline's lost exit code, tools that log an error and exit 0 |
| L83 | an edited file that a pin file (`*pins*.json`, `.sha256` or `.txt`, up to three folders below the project root, `record/` skipped) lists under another hash; edit hook only | pins kept elsewhere, projects rooted at the home folder or a drive, edits made from a shell |

**A new check goes in only if** it fires on the recorded mistake, stays quiet on its fix (both in
`test_autolint.py`), and its hits on the existing repos, read one by one, are mostly real. A check for L29 (`all()`
over rows that may be empty) was left out: all ten hits were correct code.

`claimcheck.py <doc.md...>` takes each decimal outside code from the write-up and looks for it in the data files the
write-up cites in backticks (`.json`, `.jsonl`, `.csv`, `.tsv`, `.txt`, `.log`), at its printed precision, as it is or
as a percentage, and with the same sign when the text writes one. It lists the numbers found nowhere and the files it
could not read, and exits 1 if there are any. A listed number may be derived or cited another way: look it up. A match
is not proof. With each matching number's last digit place shifted by 1 to 9, over two projects' write-ups, it caught 88% of the wrong numbers of 4 or more digits, 59% of
3 and 28% of 1 or 2, so matches under 4 digits are counted as weak.

## skillcheck.py

Flags a skill folder without a valid `SKILL.md`, an installed skill missing, copied or mislinked in a harness
folder, a dangling link, a skill devloop names that doesn't exist or one devloop never names, and a missing
`LOCAL.md`.
