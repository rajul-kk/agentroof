# Parts that work alone

Each folder installs one command, without the rest of `agentroof`. The code itself is in [tools/](../tools), so the parts and
the whole suite never drift apart.

| Folder | Command | Problem |
|---|---|---|
| [job-queue](job-queue) | `jobq` | several agents start heavy jobs and the computer runs out of memory |
| [task-board](task-board) | `taskboard` | two agents do the same task |
| [safe-merge](safe-merge) | `safemerge` | branches that work alone break once combined |
| [worktree-care](worktree-care) | `worktrees` | cleaning up old worktrees deletes unsaved work; conflicts show up late |
| [rooms](rooms) | `rooms` | two projects or worktrees want the same port, database, cache or containers |
| [ready-check](ready-check) | `ready` | a project works here, and nobody knows what it lacks for others |

Two skills also work alone: [explain](../core/explain) and [handoff](../core/handoff). Copy the folder into your assistant's
skills folder, or install the `devloop-skills` plugin.
