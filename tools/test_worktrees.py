"""worktrees.py on real repos: what is safe to remove, what never is, and which branches clash."""
import os
import subprocess
import sys
import time

import pytest
import worktrees as w


def git(where, *args):
    return subprocess.run(["git", "-C", str(where), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(where, text, file="a.txt"):
    (where / file).write_text(text, encoding="utf-8")
    git(where, "add", "-A")
    git(where, "commit", "-qm", text[:20])


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "t")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "t@t")
    r = tmp_path / "my repo"
    r.mkdir()
    git(r, "init", "-qb", "main")
    (r / ".gitignore").write_text(".env\n*.pyc\nnode_modules/\n", encoding="utf-8")
    commit(r, "one\n")
    monkeypatch.chdir(r)
    return r


def tree(repo, name):
    where = repo.parent / name
    git(repo, "worktree", "add", "-qb", name, str(where))
    return where


def why(repo, where, idle=0):
    t = next(t for t in w.trees(repo) if os.path.samefile(t["worktree"], where))
    return w.keep(repo, t, "main", idle)


def test_only_a_merged_clean_idle_worktree_goes_and_its_branch_stays(repo, capsys):
    done, open_, fresh = tree(repo, "done"), tree(repo, "open"), tree(repo, "fresh")
    commit(done, "two\n")
    git(repo, "merge", "-q", "done")
    commit(open_, "new\n", "b.txt")
    (done / "pkg" / "__pycache__").mkdir(parents=True)
    (done / "pkg" / "__pycache__" / "x.pyc").write_text("x", encoding="utf-8")
    assert why(repo, done) is None and why(repo, open_) == "has commits that main lacks"
    assert why(repo, fresh, idle=24) == "used 0 h ago"            # just made by an agent that has not begun
    old = time.time() - 48 * 3600
    own = repo / ".git" / "worktrees" / "done"
    for f in (done, own / "HEAD", own / "index", own / "logs" / "HEAD"):
        os.utime(f, (old, old))
    assert w.main(["clean"]) == 0 and done.exists() and "add --apply" in capsys.readouterr().out
    assert w.main(["clean", "--apply"]) == 0
    assert not done.exists() and open_.exists() and fresh.exists() and "done" in git(repo, "branch")


def test_a_squashed_branch_counts_as_merged(repo):
    where = tree(repo, "squashed")
    commit(where, "two\n")
    commit(where, "three\n")
    git(repo, "merge", "-q", "--squash", "squashed")
    git(repo, "commit", "-qm", "squash")
    commit(repo, "later\n", "c.txt")
    assert why(repo, where) is None


@pytest.mark.parametrize("make,says", [
    (lambda d: (d / "a.txt").write_text("edit", encoding="utf-8"), "a.txt"),
    (lambda d: (d / "note.txt").write_text("new", encoding="utf-8"), "note.txt"),
    (lambda d: (d / ".env").write_text("only copy", encoding="utf-8"), ".env"),
    (lambda d: (git(d, "update-index", "--assume-unchanged", "a.txt"), (d / "a.txt").write_text("hidden", encoding="utf-8")), "a.txt"),
    (lambda d: git(d, "worktree", "lock", "--reason", "on a USB disk", str(d)), "on a USB disk"),
], ids=["edited", "untracked", "ignored", "hidden-from-status", "locked"])
def test_what_only_the_folder_holds_keeps_it(repo, make, says):
    where = tree(repo, "x")
    make(where)
    assert says in why(repo, where)


def test_commits_on_no_branch_keep_it(repo):
    where = repo.parent / "loose"
    git(repo, "worktree", "add", "-q", "--detach", str(where))
    commit(where, "two\n")
    assert why(repo, where) == "has commits that main lacks"


def test_linked_dependencies_are_not_emptied(repo):
    """Deleting through a node_modules that links to the main folder's would empty that one."""
    real, where = repo / "node_modules", tree(repo, "x")
    real.mkdir()
    (real / "dep.js").write_text("x", encoding="utf-8")
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(where / "node_modules"), str(real)], check=True, capture_output=True)
    else:
        (where / "node_modules").symlink_to(real)
    w.main(["clean", "--apply", "--idle-hours", "0"])
    assert (real / "dep.js").exists() and (where / "a.txt").exists()


@pytest.mark.skipif(os.name != "nt", reason="only Windows refuses to delete a folder in use")
def test_a_folder_in_use_is_left_whole(repo, capsys):
    where = tree(repo, "x")
    p = subprocess.Popen([sys.executable, "-c", "input()"], cwd=where, stdin=subprocess.PIPE)
    try:
        time.sleep(0.5)
        assert w.main(["clean", "--apply", "--idle-hours", "0"]) == 1
        assert "could not be removed" in capsys.readouterr().out and (where / "a.txt").exists()
    finally:
        p.communicate(b"\n")


def test_conflicts_are_seen_before_anything_is_committed(repo, capsys):
    one, two, three = (tree(repo, n) for n in ("one", "two", "three"))
    commit(one, "from one\n")
    (two / "a.txt").write_text("from two, not saved\n", encoding="utf-8")
    commit(three, "elsewhere\n", "b.txt")
    before = git(two, "status", "--porcelain")
    assert w.main(["conflicts"]) == 1
    out = capsys.readouterr().out
    assert "one and two: a.txt" in out and "three" not in out and git(two, "status", "--porcelain") == before
    git(two, "checkout", "-q", "a.txt")
    assert w.main(["conflicts"]) == 0
