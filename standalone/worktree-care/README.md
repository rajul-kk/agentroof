# worktree-care

Agents leave git worktrees behind, and cleaning them up by hand or by app can delete work that was never committed. `worktrees`
removes only those that hold nothing you could lose, and tells you early which branches will conflict.

```bash
uv tool install "git+https://github.com/rajul-kk/agentroof#subdirectory=standalone/worktree-care"

worktrees                    # each worktree: safe to remove, or why not
worktrees clean              # what would go
worktrees clean --apply      # remove those; their branches stay
worktrees conflicts          # files that clash between any two worktrees, unsaved edits included
```

A worktree is kept when it has commits `main` lacks, unsaved or untracked files, ignored files such as `.env` or results, a lock, or
was used in the last 24 hours (`--idle-hours`). `--into <branch>` uses another branch than `main`. Needs git 2.38 or newer.

It judges against your local `main`, so pull first. Details: [tools/docs/records.md](../../tools/docs/records.md#worktreespy).
