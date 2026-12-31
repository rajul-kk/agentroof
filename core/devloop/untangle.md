# devloop step 4: untangle

The refactor itself follows the `untangle-codebase` skill (third-party, installed separately; any refactor skill
that removes hidden and needless links can stand in). In this loop:

- This is devloop step 4 and is mandatory unless the owner's loop turns it off (a gate's own pass stays): no commit before it has run on the code the change touched plus whatever
  that links to. A new repo's first run covers the whole codebase as a goal of its own.
- **One pass per gate** over the code the gate touched (its folder plus the package or scripts it changed or
  calls), logged with the gate id, before the gate's commits.
- The "Ask" step (Comments / Tests) is asked once per repo and the answer kept in the repo's decision log
  (`docs/untangle-log.md`, untracked); LOCAL records the answers so far. Don't re-ask each iteration.
- Evidence: the untangle receipt records the code-graph counts for the last commit and for the change (cycles at
  startup, all cycles, hidden, needless and volatile links); a rise in cycles or hidden links is fixed or explained in
  the report. `python <tools>/codegraph.py <repo> --paths ...` gives the detail; with `small_code` on, `/ponytail-debt` lists
  `shortcut:` comments (each fixed or logged) and `/ponytail-audit` covers a whole-gate pass.
- **Separation:** `python <tools>/separation.py <repo>` gives each file a role and lists what is worth a look (`--all`: every
  file). Read the notes on the files the change touched; fix, or say in the report why it stays:

  | Role | It is | Keep it so |
  |---|---|---|
  | shared | used by 3 or more files | one subject, few imports of its own, seldom changed; nothing that serves only one user |
  | part | used by 1 or 2 files | one job, reached through a few functions |
  | entry | used by none: a command, page or script | puts parts together; logic another file needs moves to a part |
  | test | checks a part | free to import what it tests |

  An import loop: move what both sides need into a third file, or pass it in. A long file or function: split by subject, not
  by length, and only when the halves would change for different reasons. Files that keep changing together without an
  import: name what they share, or merge them. A link that seldom changes together is no fault: never remove an import
  for the count alone.
- Behaviour unchanged at the end: tests plus a before/after run on real data (outputs by sha256).
- Remove implicit state machines (mode flags, required call orders, module-level mutable state), tangled functions
  (several jobs, boolean parameter lists) and tangled tests (several behaviours, order or shared state), in the
  existing code too.
- Receipt: `receipts.py untangle <paths>` (`review-round`).
