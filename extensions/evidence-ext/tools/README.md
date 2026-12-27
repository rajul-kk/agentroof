# Evidence extension tools

On only where the machine installed `evidence-ext`. They run through `devloop.py` and the core `taskgraph.py`,
which put the core tools they import on the path; run directly, they don't start.

| Tool | Does |
|---|---|
| `evidence.py` | verifies a protected task's pinned manifest or build report for its attempt |
| `quality.py`, `quality.json` | runs the same tests on a commit and on the working tree, and compares them |
| `buildreport.py`, `importrules.py` | the report checks and import rules both share |

## evidence.py

`taskgraph.py` protects a task that has `acceptance` (claims, attempt ids and leases: the core README). A trusted reviewer then sets `{"manifest": PATH, "pin": SHA256}` (numerical claim) or `{"report": PATH, "pin":
SHA256}` for a build report from `devloop.py quality REPO REF PROFILE OUTPUT --task TASK --attempt ID`. A frozen report
(one with any of `checker`, `contracts` or `required_contracts`) also needs `checker`, `ref`, `author`, `review` and `review_pin` in the
policy for an independent review receipt; an ordinary report takes none of them. Paths are relative to the graph's folder and must
stay under it, spelled exactly. `done` runs `evidence.validate` outside the lock, then refuses if the task changed
meanwhile; any state but `valid` (`stale`, `unknown`, `failed`, `unsupported`) refuses completion. A manifest pins
each declared input's digest plus result, tests and review records bound to the task, attempt, command and
toolchain, and to its `run_id` when the manifest or a record names one; numbers are parsed as exact decimals and the claim compared exactly within its tolerance. The graph and pins are trusted: this
catches stale or mismatched evidence, not a writer who controls both pin and evidence.

## quality.py

From the checkout, `python -B tools/devloop.py quality . HEAD extensions/evidence-ext/tools/quality.json ../comparison.json` writes a new
report. Use trusted sources: this executes tests with your permissions. The profile selects directories (`paths`),
Python search `roots`, pytest `tests`, generated file `outputs`, allowed external import names (`external`) and
`policy`. Include the roots and all fixtures in paths. The supplied profile runs seven smoke tests, not the full suite, over the core and extension tools.

The reference is a resolved Git commit with checkout filters. The candidate includes tracked files as they are on
disk and nonignored new files, minus deletions. CRLF-only differences are listed separately. Each side runs twice in fresh directories with scratch home,
config, logs and slots, an empty pytest configuration, local conftests, no plugin autoload and hash seed zero.
The report records file and output hashes, interpreter and installed distribution fingerprints, test outcomes,
warnings, public module function arguments, elapsed seconds and peak traced Python allocations (not process RAM).
`changes.functions` compares non-test functions, methods and nested helpers by file and qualified name. It shows physical span,
control decisions and deepest nesting, ignoring moves that only shift line numbers. Decisions count if/else-if,
conditional expressions, loops, exception handlers and match cases, excluding nested definitions. Added and
removed functions are separate entries. Use these as review prompts, not scores or blocking thresholds.
This detects differences; it does not lock dependencies or reproduce an entire machine.

`clean` concerns the selected checks and output bytes only. Inspect changes and architecture separately. A failed
baseline, missing check, unstable repeats, timeout, execution error, incomplete scan or environment mismatch is
not a clean comparison. Outcomes are advisory: read the JSON, not the process exit code. A malformed profile or
existing output fails the command. `policy.allowed` maps source globs to permitted target globs; unmatched
sources are unrestricted. Exceptions name an exact source, target and phase with a reason and an exclusive
`until` date (local YYYY-MM-DD). The report separates new, inherited, resolved and waived edges, flags expired
waivers still in use and compares eager cycle groups by membership. No hook enforces the report.
