# Code health: how a repo's files depend on each other, and speed

The list of every tool is in [../README.md](../README.md).

## codegraph.py

`python tools/codegraph.py . --paths tools extensions/orchestration-ext/tools extensions/evidence-ext/tools --roots tools extensions/orchestration-ext/tools extensions/evidence-ext/tools --json` scans Python imports and compares them with
co-change over the last 400 commits by default. It reports hidden, needless and volatile links, cycles across all
imports and eager cycles separately. An import counts as needless only when it is not a test's and fewer than three
files use the module, since a widely shared module is meant to change on its own. Edges carry a phase (eager, deferred inside a function, or type-only under
`TYPE_CHECKING`) and spelling (bare, package or relative). Explicit roots index targets beyond the scanned paths;
plain scripts also look beside themselves. See `errors` for ambiguous roots or parse problems and `unresolved`
for unknown imports. Static imports are estimates: dynamic imports, package side effects and runtime path edits
are outside the model. Each invocation reads the current files. `counts(repo, ref=None)` gives the number of files,
imports and each kind of link for a commit or the working tree, resolving imports the default way (packages, and
scripts beside each other); pass `--roots` to the CLI to see links between script folders.

## separation.py

`python separation.py <repo> [--all]` gives each file a role: shared (3 or more files use it), part (1 or 2), entry (none) or
test, with the first line of its docstring. It lists a file as worth a look when it is in an import loop, is over 500 lines,
has a function or class over 100 lines, is shared yet changes at least twice as often as 3 or more of its users, keeps changing with a file it does
not import, or has no docstring. Without `--all` only those are printed; the dashboard's Code tab lists the same. The limits
are where to look, not pass marks. `load_loop` is the edit hook's check: it follows load-time imports from the edited file
for at most 3 seconds and says nothing past that. Imports through a changed `sys.path` are not seen.

## graphview.py

`python graphview.py <repo> <out.html>` draws the working tree's imports as one HTML file that works offline, an arrow from each
module or file to one it imports; the dashboard's code tab draws the same picture, and choosing a box there looks inside it.

| Option | Shows |
|---|---|
| none | the project's modules, or its files when there are no named modules and at most 25 files; tests left out |
| `--at <module or folder>` | what is inside it, tests left out |
| `--at <file>` | what imports the file and what it imports, tests included |
| `--against <commit>` | new files and imports in green, removed ones dashed red; over 25 files, only the changed ones and their neighbours |
| `--check` | no drawing: lists modules that import each other in a loop and files that could not be read; exits 1 if there are any |

Links in a loop are red. Folders are the modules unless `graph.json` at the repo root names them, first match wins:
`{"modules": {"Jobs": ["tools/launch.py", "tools/slot*.py"]}}`. Past 25 boxes it asks for a folder, a file or a commit.
It reads imports only: data, processes and shared files don't show.

`graphview.py` chooses the boxes and links; `graph.js` draws them, placed by ELK's layered layout. `elk.bundled.js` is elkjs
0.11.1, unchanged, under EPL-2.0 (`elk.LICENSE.md`).

## bench.py

`python bench.py <name>`, from anywhere in a repo, runs a benchmark named in the `bench.json` at its root on a commit
(`--against`, default `HEAD`; `--base DIR` for a checkout you prepared) and on the working tree. `bench.json` holds
`{"<name>": {"cmd": [...], "setup": [...], "outputs": [...]}}`; only `cmd` is needed. The commit is checked out into a
temporary shared clone, so the working tree and the repo's worktree list are never touched. Untracked files and
installed dependencies are not in that copy: use `setup` or `--base`.

Each side runs once to warm up, then `--repeats` times (default 7, at least 5) turn about. The numbers are medians. A
change is the median difference between the two runs of a round, so a busy spell that slows both cancels out, and
counts only beyond three standard errors plus 1% of the baseline (resampled from 167 timed pairs of identical code: a
wrong `faster` in 0.4% of comparisons at 7 repeats, 0.8% at 5). Time is wall time, start-up
included; memory is the whole process tree on Windows and the largest process elsewhere (`proc.run_measured`).

| Verdict | Meaning |
|---|---|
| `faster` | less time, and none of the below: the only result to keep |
| `no change` | any difference in time is within the noise |
| `slower`, `more memory` | worse by more than the noise |
| `output changed` | the `outputs` files (or, with none named, what the command printed) differ from the baseline's |
| `unstable output` | the baseline's own runs differ, so nothing can be compared |
| `more tangled` | more import cycles or hidden links between Python files (`codegraph.counts`) |

It exits 0 on `faster` and `no change`, 1 otherwise, and logs a `bench` event that the dashboard's Code tab lists.
A run that fails, or doesn't write a named output, stops it with that run's last output. The rules for when to run it
and how to climb are in `core/devloop/speed.md`.
