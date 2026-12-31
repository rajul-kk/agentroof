# safe-merge

Two agents' branches can each pass their tests, merge without a conflict, and still break together. `safemerge` finds out
first: it merges a branch with the newest `main` in a throwaway worktree and runs your tests on the result.

```bash
uv tool install "git+https://github.com/rajul-kk/agentroof#subdirectory=standalone/safe-merge"

safemerge my-branch pytest -q           # does it work with main as it is now? changes nothing
safemerge --land my-branch pytest -q    # the same, then moves main to exactly what was tested
```

- If the merge conflicts or the tests fail, it says so, exits 1, and `main` stays where it was.
- If `main` moves while the tests run, they run again on the new one (up to 3 times).
- It never pushes. It runs your repo's commit hooks, and refuses a branch whose worktree has uncommitted changes.
- The throwaway copy holds only committed files. If your tests need installed packages or an `.env`, make the command a
  script that sets them up. `--into <branch>` uses another branch than `main`.

It finds only what your tests find. Details: [tools/docs/records.md](../../tools/docs/records.md#safemergepy).
