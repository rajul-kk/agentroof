---
name: devloop
description: A dev loop for agent-driven code and research repos - the step order and which skill runs each step (lints first, write, review round, untangle, lints, docs update, last review, tests, receipts, commit). Use when the owner says "use agentroof" or "use devloop", writes "Goal: ... Done when: ..." and at the start of any goal, loop step, gate, heavy job or commit, after compaction, and before reporting a goal done.
---

# Dev loop (router)

The order of the steps and which skill runs each; each procedure lives once, in its own skill. Machine, owner, repo
and agent values are in **LOCAL** (`LOCAL.md` beside `core/`; read once per session). The skills are binding: open
the one that governs a step before acting, and before reporting done check the work against it.

## Always on

| What | Where |
|---|---|
| Hard rules (no skipped git hooks, claims, each installed module's rules) and the **house rules** the owner turned on (`devloop.py settings`; off means the owner hasn't asked for it: don't apply or mention it) | the harness's global instructions; enforced by `<tools>/hooks.py` and git hooks |
| Session status: tasks, jobs, RAM, disk, slots, commit timer, memory and skill drift, learning (open incidents, repeats, enforced share, job timing) | SessionStart hook; rerun `python <tools>/loop.py status` at each step |

## Session or goal start

0. **Guided onboarding** (only when unconfigured or asked): if `~/.devstack.json` is missing, `devloop.py detect --json`
   reports `config.configured == false`, or the owner asks to configure/onboard, run `python <tools>/devloop.py detect --json`
   (read-only) and show a compact choices table: detected environment, autonomy preset (`supervised` / `balanced` /
   `autonomous` / keep defaults), loop preset (`full` / `no-triage` / keep), projects and cross-thread enrollment, resource and usage limits, optional modules
   (`install.py` preview only), and the dashboard entrypoint. Write nothing until the owner responds;
   always show the `devloop.py onboard ...` preview diff before running `--apply`. Skip when already configured.
1. Read the status block; before a heavy job, `most memory` says what fills the machine. After a reboot, `devloop.py tick` restarts what `services` lists; restart any other
   scheduler and relaunch dead jobs (`commit-queue`, `jobs`, whichever are installed); log it in `context.md`.
2. Resuming: read `handoff.md` first if it exists (`handoff`) and check its jobs, files and next action against
   reality; the records below win where they disagree. The status block's `loose ends` are unmerged branches and
   uncommitted worktrees. For one that touches my goal, check who holds it (claims, `handoffs list`, a session still
   running, its age). Nobody: read its diff from here and use it before giving that work out again. Somebody, or in doubt: leave it
   alone and don't start the same work. Never edit or reset another worktree. Then `plan.md` (or `goals.md` and `ambitions.md`), the `context.md` tail,
   `tasks.json` (`taskgraph.py <tasks.json> next|blocked|check`) and the project files LOCAL names.
3. Before a todo goal, grep `context.md`, `context-archive.md`, `decisions.md`, the repo and its history (and the
   commit queue, if installed) for its number and keywords; finish what exists instead of redoing it.
4. **Claim the task** before working on it (`orchestration`: Claims). Delegated work, reviews by other agents,
   the owner's pause, and background services: `orchestration`. Away mode, the owner inbox, usage budgets and `ps`,
   only in a project opted in under `orchestration` in `~/.devstack.json`: `orchestration-ext`.
   A task with `acceptance` needs proof before done: `evidence-ext`. A research hypothesis, where installed: `devloop-research`.
5. Re-read this skill at each goal start, after compaction, and before reporting a goal done.

## Goals

- **An ambition is what the owner wants, as roughly as they like to say it; the tasks are mine.** `devloop.py goal "<their words>"` gives it the project's next
  number (`a12`). A rough one needs no plan approved: I break it into tasks, work them, add more as I learn, and close it with
  `met <aid> "<what shows it>"` once all are done and the result itself shows it. I add an ambition only when they ask for one (`ambition new <confidence> "<what>"
  --asked "<their words>"`) or where the setting `agent_ambitions` is on. Big work I think of myself is a task, however ambitious.
- **Tasks are mine to write, order and close, without asking:** `add <id> "<what>" --for <aid> --after <id,id> --check "<command that must pass>"`. Found work,
  follow-ups and fixes become tasks at once; `done` or `drop` ends them. A task serves an ambition or says it is upkeep.
- **Ask the owner only for what is theirs,** each as one sorted question on its task: `ask <id> <kind> "<question>" [--options "A | B"] --pick "<answer>: <why>"`.

  | Kind | When |
  |---|---|
  | `choose` | they pick between 2 to 4 answers: a pass mark, a licence, a direction |
  | `approve` | a yes or no to what I may not do alone: a cost (the question holds the number), anything others will see (a release, a pull request, an email), deleting their files, changing their setup |
  | `check` | they judge a result with their own eyes |
  | `do` | only they can: sign in, sign, plug in, or give a fact or file only they have |

  All but `do` need my recommendation. Their answer: `decide <id> "<their words>"`, which hands the task back to me. Only their own words count.
- **A goal with a finish line** ("Goal: ... Done when: ... Limits: ...") gets one approval and a final check:
  1. In the project's folder, `devloop.py goal "<their words>"`. Limits are theirs; never invent or widen one.
     Where it plainly serves a live ambition (`devloop.py ambitions`), add `Under: <aid>` and say so when you show the plan.
  2. Plan 1-3 tasks: `add <id> <what>`, `serve <id> <gid>`, `deps` where one needs another, and `verify <id> <command>` where a command can settle it.
  3. Show the goal, "done when", limits and tasks in one short message and ask for one yes. Then `approve <gid> "<their words>"`;
     only their own reply counts. Nothing in the plan can be claimed before it.
  4. Work the tasks through the loop. More tasks may join under the same yes while they stay inside the limits; crossing a limit,
     or changing "done when", is a new question.
  5. When all are done, claim `<gid>-check`. An agent that did none of the work does it if there is one. Look at the result itself, run
     what "done when" names, then `met <gid> <agent> <attempt> "<what shows it>"`. Not met: release the check, add the missing
     task, go on. Report each part of "done when" with its evidence.
- `goals.md` (1-2 days of work) and `ambitions.md` (long term), both untracked, kept short. Pop a goal when done,
  failed or impossible (the why goes in the commit or report); add goals only when promising. Empty list: stop and
  ask.
- **A project with a written `plan.md`** (`tasks-plan.md` where `plan.md` is the project's own) keeps no `goals.md` or `ambitions.md`: the prose goes on the task or ambition itself
  (`devloop.py note <id or aid> "<text>"`), and the page is written from `tasks.json` after every change, so never edit it. Start a new project
  that way (`devloop.py page`, once it has a task list); move an older one over only on the owner's word.
- **One source each, without it:** `tasks.json` owns status, order and claims; `goals.md` owns the prose, one heading per goal
  tagged `[task: <id>]`. `taskgraph.py <tasks.json> goals <goals.md>` lists mismatches; fix both in one step.
- **Task names** say what the task does to someone who has read nothing else: `measure-page-speed`, not `d2-gate` or `t1`; `what` is one plain line of 4-30
  words, results and detail go in its `note` (or `goals.md`) or `context.md`. With the `task_names` rule on, `add` and `claim` refuse a new task without that.
- **Ambitions** live in `tasks.json`, numbered per project, with prose in `ambitions.md`
  under the same id. Every goal names the ambition it serves (`serve <task> <aid>`), or says it is upkeep. An
  ambition with no live goal, or all goals done, shows as `HASH`: break it into the next 1-3 concrete goals (what,
  where, how we know it's done), or ask the owner whether it is achieved. Hashing out a direction that is the
  owner's call (scope, a new bar) is a question, not a goal.
- **Task chaining:** each ambition's tasks are chained by `deps`, each with `uses` for what it holds
  while running (`slot:medium`, `heavy`, `reviewer`, `kaggle`, `file:<path>`). `taskgraph.py <tasks.json> plan
  [aid]` shows waves, free tasks and shared-resource clashes; read it at each goal start and before reporting, and
  re-chain whenever a plan changes, so the graph, not memory, says what runs next.
- **Breadth and depth:** keep as many tasks moving as the compute limits allow without slowing each
  other (RAM slots, heavy lock, remote quota, reviewer and writer agents): start every unblocked task (including
  the dry or draft part of one whose run must wait), carry each on as soon as its job, review or owner answer
  returns, and work another task while a long job runs. Two tasks after one scarce resource: the one nearer a
  result first. With one agent, breadth comes from jobs, reviews and answers running while it works the next task;
  it still writes one change at a time.
- After a goal that serves an ambition, re-state its confidence (`ambition <aid> <confidence>`: "medium, because
  ..."); at low, decide with the owner whether to `retire <aid> "<their words>"`.
- **Re-plan an ambition** when a result contradicts its approach, a task serving it is dropped or blocked twice, a
  milestone finishes, or its scope, budget or deadline changes: re-state confidence, re-chain its tasks, check
  `plan`, record why in `decisions.md`. A change of direction or scope is the owner's question.
- **Stopping**: when the status block shows PAUSED for `all`, my project or my agent id, I finish the step in hand, write the
  handoff, claim nothing new and stop. Otherwise, while I hold a task or an agent task is free, I keep working; the Stop hook sends
  me back otherwise. Waiting on jobs, I start `eventlog.py wait <jobs|run:id|task:id>` in the background and end the turn; I am
  woken when they finish. I stop only when the owner says so, for an owner question, every free task waiting on a
  review or another agent, a budget or round limit, or the same task failing twice, and then end the message with
  `Stopping: <reason>`. Never write that line to get out of work. A tool call the stuck hook flags (failed three times
  unchanged) gets a new approach, not a fourth try. `resume.py` may resume an idle session with work left: it reads the
  handoff and snapshot first, like after compaction. After compaction, read `handoff.md` and the hook's `handoff-auto-<session8>.md` first. Claims use the harness
  session id (Claude Code: the transcript file name), not a thread id, or the hooks can't see them.
- Autonomy: act on my own recommendation and keep looping. Ask only for owner decisions: pass bars (unless
  delegated: `gate`), licences, assessed writing, outward-facing actions (issues, emails, PRs, publishing), paid or
  quota compute beyond approved runs, deleting their files, changes to their setup. While the status block shows AWAY
  for my scope, `orchestration-ext` says which of these I may decide and where the rest go.

## The loop (every change but a short-loop one; no step the owner's loop leaves on is skipped or shortened; the report says which ran)

**Short loop, for a small, clear change.** Only when all of these hold:

- one agent does it in one sitting, and no other agent or running job uses the files it touches;
- it is at most 3 files besides tests and docs, a revert undoes it, and a test covers what it changes;
- it touches no gate, registration, result or published claim, and nothing about security, stored data, concurrency,
  hooks, skills or tools other agents share; no benchmark runs its code; its task has no evidence policy.

It runs steps 2, 6, 8, then 3 (one review of the final diff by me, with the claim check on any doc edited: no second
model, no triage agent), 9 (`receipts.py short "<why>" <paths>`) and 10; the claim, the records and the hard rules stay.
An edit after the review needs a new review and receipt. In doubt, or once the review finds a blocker or a should, or
the change outgrows the list, run the full loop.
The report says "short loop" and why.

**The owner's loop** (`loop` in `~/.devstack.json`, set with `onboard.py loop <full|no-triage> [--set step=value]`;
the status block prints a `loop:` line unless it is the full loop) can turn steps off: `lints` (0), `speed` (2b), `review` (3:
`panel`, `self` or `off`), `triage` (within 3), `untangle` (4), `learn` (5), `docs` (6), `last_review` (7), `tests`
(8). An off step is skipped, gets no receipt, and the report lists it as off by the owner's loop. Only the owner
changes it: I never edit it, or ask for it, to get past a step. A gate (`gate`) and a task's evidence policy keep
every step, check and review they require, whatever the loop says.

| # | Step | Skill |
|---|---|---|
| 0 | Apply the lints that fit: claiming a task (`taskgraph.py ... claim`) prints the past mistakes it may repeat, from this project, the common list and imported projects; a second agent in the same folder is given a folder of its own there: work in it; a large task's `done` asks for the line that handles each mistake, then for another agent's check of those answers (`checked`); `lessons.py for <files the change touches>` prints those that fit the files. Follow them, and `lessons.py list architecture` for a design; record "Lints applied: ..." | `devloop` |
| 1 | Plan: restate it. Designing a gate, registration, dry run, task or module: read `lessons.py list architecture` in full and write "Lints checked: A.." with what the design does about each | `gate` for gates |
| 2 | Write the code with tests, in the project's own style, and as the house rules `small_code` (Ponytail, below) and `short_comments` say when they are on. A hook flags long comments (with that rule), known mistakes and an import that closes a loop after each edit: fix them before moving on. **New code goes where its subject lives**: in the file with that job, a new file only for a new job, in a shared module only with 3 or more users (roles in `untangle.md`). **A bug fix starts with a failing reproduction**, seen failing before and passing after; none possible: say why | `devloop` |
| 2b | Speed, when the change touches code a benchmark in the project's `bench.json` runs or the task is about speed: `bench.py <name>` must not say `slower`, `more memory`, `more tangled` or `output changed`; a speed task climbs, keeping only what comes out `faster` (rules and budget in `speed.md` beside this file). Record "Speed: ..." with its numbers, or that no benchmark covers the change | `devloop` |
| 3 | Review round. **Accept a finding only if its failure is reachable** by real callers and inputs; "a caller could pass X" for a script nobody calls that way, or a pinned record's impossible schema, is declined in one ledger line, so reviews don't grow speculative guards. Each fixed blocker or should is recorded: `learn.py finding <repo> <blocker\|should> "<what>" <Lnn\|new>` (the lint that should have caught it, or `new`) | `review-round` (other agents: `orchestration`) |
| 4 | Fix and untangle (mandatory unless the owner's loop turns `untangle` off; one pass per gate over the code it touched; rules in `untangle.md` beside this file) | `untangle-codebase` |
| 5 | Learn (not done while an incident is open): for each incident in `learn.py open` (review findings, failed jobs and FAIL verdicts the status scan picked up), write or widen the lint first, then `learn.py decide <id> lint\|widened\|missed <Lnn> "<why>"`, or `decide <id> none "<why>"` (a real negative result, a typo). New lints go in this project's list with `lessons.py add <category> "<rule>" "<why>"`: show the line that went wrong and the line to write instead (``Wrong: `...`. Right: `...`.``; `add` refuses one without), and give the origin and `Predicted: ...; observed: ...`. Widen one before adding one. A lint moved to the common list, or merged, keeps the code and the case of each project that hit it. Once per gate: `learn.py report` (each lint under "make a check" gets a hook, test or script and an "Enforced by", only if it fires on the recorded mistake and its hits on existing code are mostly real; an automatic check that flags correct work: `learn.py false <Lnn> "<why>"`; job estimates use its actual/expected ratios) and `memlint.py prune` (merge duplicates; a lint listed as `idle` has never been used in two weeks: make it a check, or `retire <id> "<why>"`) | `devloop` |
| 6 | Docs update: every document the change makes stale is fixed in the same change (`docs-update.md` beside this file); record "Docs updated: ..." or "Docs: none stale, checked ..." | `devloop` |
| 7 | Last review, with the claim check on any doc edited at step 6 | `review-round` |
| 8 | Lint and test suite green (LOCAL lists per-repo suites); first, for a project that runs on more than one system, `cross-os.md` beside this file | `devloop` |
| 9 | Receipts for steps 3, 4, 7 | `review-round` |
| 10 | Commit, then 3-5 lines in `context.md` | the repo's commit route (`commit-queue` if queued) |
| - | Heavy job, containers, remote compute | `jobs` |
| - | A pull request | `pr` |
| - | Context near full, session ending, work moving to another thread | `handoff` |

**Leftovers** (code too, with `small_code` on): before step 10 or a done report, delete what the change left in the project:
part files once merged, run logs once their result is recorded, intermediate data copies, build dirs, egg-info.
Keep inputs, scripts, final results and anything a doc cites; grep for references first, and ask before deleting
the owner's own files. A script that leaves debris is changed to remove it. Scratch work goes in the scratchpad.
**Code:** remove the code and test code the change left unneeded (unused functions,
parameters, flags and imports, commented-out code, debug prints, tests that duplicate another or test removed code,
probe scripts, records a probe wrote to a shared log, `.coverage` and caches). Find them at step 4 with
`vulture <dirs>` and `ruff check --select F401,F841,F811,ERA001`; delete only what is shown unused, never a check,
guard or test that something still relies on (Ponytail, below).

**Two folders, one computer:** start an app, database, container or test server through `rooms.py run <command>`, so another folder's copy keeps its
port and data. **Publishing, splitting or joining projects** is the owner's idea, never mine: once asked, `ready.py product|research|split|merge` gives the
list to plan tasks from.

## Records that last (untracked, in the project)

| File | Holds | Rule |
|---|---|---|
| `tasks.json`, and `plan.md` written from it (older: `goals.md`, `ambitions.md`) | status, order, prose; long-term aims | Goals, above |
| `context.md` | the log: 3-5 lines per commit, a line per job launch, failure, relaunch or finish (what, where, expected end, next action) | checked against reality before any status report |
| `context-archive.md` | older log entries | written by `devloop.py tidy trim` (below), not by hand |
| `decisions.md` | one row per decision: id (D1..), date, who (owner words quoted), decision, why, evidence, supersedes | a row for each owner decision, re-plan, reverted approach or choice a later session could undo by mistake; never edit a row, supersede it. **A rule that also covers later work** gets its own row, `Standing: <the owner's rule>`, also when nothing falls under it yet: never `not needed yet`. The status block shows it to every session until a row supersedes it. Quote it in each brief it touches; the first change under it adds a test that finds every case by itself (all commands, not a list), named under evidence by a superseding `Standing:` row. A change that breaks one is not done, and only the owner lifts one |
| `handoff.md` | the current state for the next session | `handoff` |

Back up a ledger before a large edit (`<file>.bak-<date><tag>`).

**Notes grown too long.** Every session pays for these files, so each has a size limit (`LIMIT_KB` in `tidy.py`), and the status
block's `tidy:` lines name one that is over it. Shorten it before the next goal; when another session works in that project, tell it
first:

1. `devloop.py tidy trim <file>` lists the headings, and the lines that may still matter, in the part that would go.
2. Read that part itself, not only the list. Write what a later session still needs to a scratch file: standing rules and owner
   words, open items checked against `tasks.json` and the queue, facts recorded nowhere else. Where another file holds it, point there.
3. `devloop.py tidy trim <file> --carry <scratch file> --apply`. The rest goes word for word to `<name>-archive.md`.

`goals.md`, `ambitions.md` and `handoff.md` are not logs: write the shorter version and pass it as `--carry` with `--keep-kb 0`.
Backup files the block counts: delete your own once the change they guard has held, and ask about the others.

## Ponytail

With the house rule `small_code` on, all code is written and reviewed with the ponytail plugin (DietrichGebert/ponytail): the smallest complete change
(reuse, stdlib, then the least new code; every caller, test and fixture finished) at step 2, `/ponytail-review` at
step 3, `/ponytail-debt` and `/ponytail-audit` at step 4. Without the plugin, read its rule file (LOCAL's Tools).
Lints, receipts, gate and owner rules beat its minimalism: never delete a validity check, guard or test because it
calls it unneeded, only with evidence nothing depends on it.

## Reporting

Follow `explain`: tables for comparisons, results, status, findings and the ledger; prose for the verdict and the
caveats. Every report says which loop steps ran, which lints were added ("no new lints" is valid), which docs were
updated ("none stale", with what was checked, is valid) and what is open for the owner.
