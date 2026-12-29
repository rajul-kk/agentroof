"""Does a branch still work once it is combined with the newest main? Merge it in a throwaway worktree and run the tests there.

CLI: safemerge [--into main] [--land] <branch> <test command>...
     Without --land nothing changes. With it, main moves to the tested merge, and only if main is still what was tested.
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

import proc

TRIES = 3    # main moving during every one of these means something else lands faster than the tests run


def git(where, *args, check=True):
    r = subprocess.run(["git", "-C", str(where), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if check and r.returncode:
        raise SystemExit(f"git {args[0]}: {(r.stderr or r.stdout).strip()}")
    return r.stdout.strip() if check else r


def checked_out(repo, branch):
    """The worktree that has `branch` checked out, or None."""
    for entry in git(repo, "worktree", "list", "--porcelain").split("\n\n"):
        lines = entry.splitlines()
        if f"branch refs/heads/{branch}" in lines:
            return Path(lines[0].removeprefix("worktree "))
    return None


def commit_of(repo, branch):
    return git(repo, "rev-parse", "--verify", f"refs/heads/{branch}")


def combine(repo, tree, branch, tip, main, test, land):
    """In `tree`, at main's tip: merge `tip`, test it, and return the merge commit, or True when it is not to land."""
    r = git(tree, "merge", "--no-commit", "--no-ff", tip, check=False)
    if r.returncode:
        clash = git(tree, "diff", "--name-only", "--diff-filter=U").splitlines()
        raise SystemExit(f"{branch} does not merge into {main}: " + (", ".join(clash) or (r.stderr or r.stdout).strip()))
    code = subprocess.run([proc.exe(test[0]), *test[1:]], cwd=tree, check=False).returncode
    if code:
        raise SystemExit(f"{branch} merges into {main} but the tests fail on the result (exit {code}); {main} is unchanged")
    if not land:
        return True
    git(tree, "commit", "-q", "-m", f"Merge branch '{branch}'")    # runs the repo's own commit hooks, which may refuse
    return git(tree, "rev-parse", "HEAD")


def advance(repo, main, old, new):
    """Move `main` from `old` to `new`, with its files where it is checked out; False when it is no longer at `old`."""
    if commit_of(repo, main) != old:
        return False
    if tree := checked_out(repo, main):
        r = git(tree, "merge", "-q", "--ff-only", new, check=False)
    else:
        r = git(repo, "update-ref", f"refs/heads/{main}", new, old, check=False)
    if r.returncode and commit_of(repo, main) == old:
        raise SystemExit(f"the result passes, but {main} could not move: {r.stderr.strip()}")
    return not r.returncode


def run(repo, branch, main, test, land):
    if (home := checked_out(repo, branch)) and git(home, "status", "--porcelain", "--untracked-files=no"):
        raise SystemExit(f"{home} has uncommitted changes, which would not be tested: commit them first")
    for _ in range(TRIES):
        old, tip = commit_of(repo, main), commit_of(repo, branch)
        if git(repo, "merge-base", old, tip) == tip:
            raise SystemExit(f"{branch} has nothing that {main} lacks")
        with tempfile.TemporaryDirectory(prefix="safemerge-", ignore_cleanup_errors=True) as tmp:
            tree = Path(tmp, "tree")
            git(repo, "worktree", "add", "-q", "--detach", str(tree), old)
            try:
                new = combine(repo, tree, branch, tip, main, test, land)
            finally:
                git(repo, "worktree", "remove", "--force", str(tree), check=False)
        git(repo, "worktree", "prune")
        if not land:
            return f"{branch} and {main} work together; nothing was changed"
        if advance(repo, main, old, new):
            return f"{branch} is in {main}, as {new[:10]}"
        print(f"{main} moved while the tests ran; testing again on the new one", file=sys.stderr)
    raise SystemExit(f"{main} moved during each of {TRIES} runs; nothing landed")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="safemerge", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--into", default="main", help="the branch to combine with (default: main)")
    ap.add_argument("--land", action="store_true", help="move that branch to the result if the tests pass")
    ap.add_argument("branch")
    ap.add_argument("test", nargs=argparse.REMAINDER, help="the command that tests the result, run in its folder")
    a = ap.parse_args(argv)
    test = a.test[a.test[:1] == ["--"]:]
    if not test:
        ap.error("no test command")
    print(run(git(".", "rev-parse", "--show-toplevel"), a.branch, a.into, test, a.land))
    return 0


if __name__ == "__main__":
    sys.exit(main())
