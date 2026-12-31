"""Which git worktrees can go without losing anything, and which will conflict when merged? Nothing changes without `clean --apply`.

CLI: worktrees [status] [--into main] [--idle-hours 24]    each worktree: safe to remove, or why not
     worktrees clean [--apply]                             remove the safe ones; their branches stay
     worktrees conflicts                                   files that clash between any two of them, unsaved edits included
"""
import argparse
import itertools
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

# made again by the tool that made them; any other ignored file (.env, results) exists only here
CACHES = {"__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", "node_modules", ".venv", "venv"}


def git(where, *args, ok=(0,)):
    r = subprocess.run(["git", "--no-optional-locks", "-C", str(where), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", check=False)
    if r.returncode not in ok:
        raise SystemExit(f"git {args[0]} in {where}: {(r.stderr or r.stdout).strip()}")
    return r.stdout


def trees(repo):
    """Every worktree as {worktree, HEAD, branch, locked, ...}, the main one first."""
    entries = git(repo, "worktree", "list", "--porcelain", "-z").split("\0\0")
    return [dict(line.partition(" ")[::2] for line in e.split("\0") if line) for e in entries if e]


def name(t):
    return t.get("branch", "").removeprefix("refs/heads/") or t["HEAD"][:10]


def merged(repo, tip, main):
    """Whether merging `tip` would change nothing in main: it is in there, also after a squash or a rebase."""
    r = git(repo, "merge-tree", "--write-tree", main, tip, ok=(0, 1)).split()
    return r[0] == git(repo, "rev-parse", f"{main}^{{tree}}").strip()


def start(repo, task):
    """A new worktree beside the project for one task, on the branch task/<task>; the one it has already, if any."""
    known, branch = trees(repo), f"task/{task}"
    if have := next((t["worktree"] for t in known if name(t) == branch), None):
        return Path(have)
    main = Path(known[0]["worktree"])
    dest = main.parent / f"{main.name}-{task}"
    if dest.exists():
        raise SystemExit(f"{dest} exists already")
    old = git(repo, "branch", "--list", branch).strip()
    git(repo, "worktree", "add", "-q", *((str(dest), branch) if old else ("-b", branch, str(dest))))
    return dest


def unsaved(where):
    """(what only this folder holds, the caches in it)."""
    lines = git(where, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all", "--ignored=traditional").split("\0")
    ignored = [n[3:] for n in lines if n.startswith("!!")]
    cached = {n: next((i for i, part in enumerate(Path(n).parts, 1) if part in CACHES), 0) for n in ignored}
    caches = {Path(*Path(n).parts[:i]) for n, i in cached.items() if i}
    hidden = [n[2:] for n in git(where, "ls-files", "-v", "-z").split("\0") if n and (n[0].islower() or n[0] == "S")]
    return [n[3:] for n in lines if n and not n.startswith("!!")] + [n for n in ignored if not cached[n]] + hidden, caches


def last_used(where):
    """Newest of the folder and git's own notes on it: a fresh worktree looks merged and clean too."""
    own = Path(git(where, "rev-parse", "--absolute-git-dir").strip())
    return max(f.stat().st_mtime for f in (Path(where), own / "HEAD", own / "index", own / "logs" / "HEAD") if f.exists())


def keep(repo, t, main, idle_hours):
    """Why this worktree must stay, or None when removing it loses nothing."""
    where = Path(t["worktree"])
    if not where.is_dir():
        return "its folder is missing (git worktree prune)"
    if "locked" in t:
        return "locked" + (f": {t['locked']}" if t["locked"] else "")
    if Path.cwd().resolve().is_relative_to(where.resolve()):
        return "you are in it"
    if not merged(repo, t["HEAD"], main):
        return f"has commits that {main} lacks"
    if only := unsaved(where)[0]:
        return f"{len(only)} unsaved or ignored: {', '.join(only[:3])}{' ...' if len(only) > 3 else ''}"
    if (age := (time.time() - last_used(where)) / 3600) < idle_hours:
        return f"used {age:.0f} h ago"
    return None


def remove(repo, where):
    """Remove one safe worktree; raises OSError or SystemExit, with every tracked file in place, when something uses it."""
    if os.name == "nt":    # a folder in use cannot be renamed; git would stop halfway through deleting it
        probe = where.with_name(where.name + ".removing")
        where.rename(probe)
        probe.rename(where)
    for c in unsaved(where)[1]:
        shutil.rmtree(where / c)    # refuses a link, and never follows one inside
    git(repo, "worktree", "remove", str(where))    # no --force: git refuses if anything new appeared


def snapshot(t):
    """A commit of the worktree as it is now, its edits to tracked files included; changes nothing there."""
    return git(t["worktree"], "stash", "create", ok=(0, 1, 128)).strip() or t["HEAD"]    # 128: in the middle of a merge


def conflicts(repo, main):
    """[(name, name, files)] for every two worktrees, and each of them with main, that do not merge."""
    tips = {main: main} | {name(t): snapshot(t) for t in trees(repo) if "bare" not in t and Path(t["worktree"]).is_dir()}
    out = []
    for a, b in itertools.combinations(tips, 2):
        got = git(repo, "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", tips[a], tips[b], ok=(0, 1)).split("\0")
        if files := [f for f in got[1:] if f]:
            out.append((a, b, files))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="worktrees", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", nargs="?", choices=("status", "clean", "conflicts"), default="status")
    ap.add_argument("--into", default="main", help="the branch finished work ends up in (default: main)")
    ap.add_argument("--idle-hours", type=float, default=24, help="keep a worktree used more recently than this (default: 24)")
    ap.add_argument("--apply", action="store_true", help="with clean: remove them")
    a = ap.parse_args(argv)
    repo = trees(".")[0]["worktree"]
    git(repo, "rev-parse", "--verify", f"{a.into}^{{commit}}")
    if a.what == "conflicts":
        found = conflicts(repo, a.into)
        for x, y, files in found:
            print(f"{x} and {y}: {', '.join(files)}")
        print(f"{len(found)} pairs conflict" if found else "no two of them conflict")
        return 1 if found else 0
    failed = 0
    for t in trees(repo)[1:]:
        why, where = keep(repo, t, a.into, a.idle_hours), Path(t["worktree"])
        done = "safe to remove"
        if not why and a.what == "clean" and a.apply:
            try:
                remove(repo, where)
                done = f"removed; branch {name(t)} is still there" if "branch" in t else "removed"
            except (OSError, SystemExit) as e:
                failed, why = 1, f"could not be removed: {e}"
        print(f"{'keep' if why else 'ok  '}  {where}  ({name(t)})  {why or done}")
    if a.what == "clean" and not a.apply:
        print("nothing was removed; add --apply")
    return failed


if __name__ == "__main__":
    sys.exit(main())
