"""The parts that install alone: safemerge on real repos, and each folder of standalone/ with only the files it lists."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import safemerge

TOOLS = Path(__file__).resolve().parent
PARTS = sorted((TOOLS.parent / "standalone").glob("*/pyproject.toml"))
CHECK = [sys.executable, "-B", "-c", "import a, b; assert a.unit() == b.wants"]


def git(where, *args):
    return subprocess.run(["git", "-C", str(where), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def commit(where, **files):
    for name, text in files.items():
        (where / f"{name}.py").write_text(text, encoding="utf-8")
    git(where, "add", "-A")
    git(where, "commit", "-qm", "work")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """main, plus two branches that each pass alone and merge without a conflict, but break together."""
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "t")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "t@t")
    r = tmp_path / "my repo"
    r.mkdir()
    git(r, "init", "-qb", "main")
    commit(r, a="def unit():\n    return 'cm'\n", b="wants = 'cm'\n")
    git(r, "checkout", "-qb", "metres")
    commit(r, a="def unit():\n    return 'm'\n", b="wants = 'm'\n")
    git(r, "checkout", "-qb", "report", "main")
    commit(r, c="import a\nassert a.unit() == 'cm'\n")
    git(r, "checkout", "-q", "main")
    monkeypatch.chdir(r)
    return r


def test_two_branches_that_pass_alone_but_break_together_do_not_both_land(repo, capfd):
    both = [sys.executable, "-B", "-c", "import a, b, os; assert a.unit() == b.wants; os.path.exists('c.py') and __import__('c')"]
    before = git(repo, "rev-parse", "main")
    assert safemerge.main(["report", *both]) == 0 and git(repo, "rev-parse", "main") == before    # a check changes nothing
    assert safemerge.main(["--land", "report", "--", *both]) == 0
    landed = git(repo, "rev-parse", "main")
    assert landed != before and (repo / "c.py").exists() and git(repo, "status", "--porcelain") == ""
    with pytest.raises(SystemExit, match="tests fail on the result"):
        safemerge.main(["--land", "metres", *both])
    assert git(repo, "rev-parse", "main") == landed and len(git(repo, "worktree", "list").splitlines()) == 1


def test_a_conflict_an_empty_branch_and_unsaved_work_are_refused(repo, tmp_path):
    commit(repo, a="def unit():\n    return 'mm'\n")
    with pytest.raises(SystemExit, match=r"does not merge into main: a\.py"):
        safemerge.main(["metres", *CHECK])
    git(repo, "branch", "same")
    with pytest.raises(SystemExit, match="nothing that main lacks"):
        safemerge.main(["same", *CHECK])
    git(repo, "worktree", "add", "-q", str(tmp_path / "w"), "report")
    (tmp_path / "w" / "c.py").write_text("unsaved", encoding="utf-8")
    with pytest.raises(SystemExit, match="uncommitted changes"):
        safemerge.main(["report", *CHECK])


def test_when_main_moves_during_the_tests_the_new_main_is_tested(repo, tmp_path, capfd):
    git(repo, "checkout", "-q", "--detach")            # main is checked out nowhere: the ref alone moves
    once = tmp_path / "once"
    move = (f"import pathlib, subprocess, os; p = pathlib.Path({str(once)!r}); new = not p.exists(); p.touch(); "
            f"new and subprocess.run(['git', '-C', {str(repo)!r}, 'update-ref', 'refs/heads/main', 'metres'], check=True)")
    assert safemerge.main(["--land", "report", sys.executable, "-c", move]) == 0
    assert "testing again" in capfd.readouterr().err
    assert git(repo, "merge-base", "main", "metres") == git(repo, "rev-parse", "metres")
    assert git(repo, "show", "main:c.py").startswith("import a")


def test_landing_obeys_the_repos_commit_hook(repo):
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\necho use the queue >&2\nexit 1\n", encoding="utf-8", newline="\n")
    hook.chmod(0o755)
    before = git(repo, "rev-parse", "main")
    with pytest.raises(SystemExit, match="use the queue"):
        safemerge.main(["--land", "report", *CHECK])
    assert git(repo, "rev-parse", "main") == before


@pytest.mark.parametrize("part", PARTS, ids=lambda p: p.parent.name)
def test_each_part_runs_with_only_the_files_it_lists(part, tmp_path):
    text = part.read_text(encoding="utf-8")
    command, module = re.search(r'^(\w+) = "(\w+):main"', text, re.M).groups()
    for m in json.loads(re.search(r"py-modules = (\[.*\])", text).group(1)):
        shutil.copy(TOOLS / f"{m}.py", tmp_path)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SLOTS_", "EVENTLOG", "DEVSTACK_"))}
    env.update(HOME=str(tmp_path), USERPROFILE=str(tmp_path))

    def call(*args):
        r = subprocess.run([sys.executable, str(tmp_path / f"{module}.py"), *args], cwd=tmp_path, env=env, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr
    if command == "taskboard":
        assert call("next")[0] == 1
        assert call("add", "write-first-draft", "write", "the", "first", "draft")[0] == 0 and "write-first-draft" in call("next")[1]
        assert call("claim", "write-first-draft", "ann")[0] == 0
        code, out = call("claim", "write-first-draft", "bob")
        assert code == 1 and "claimed by ann" in out
        assert call("done", "write-first-draft", "ann")[0] == 0 and "write-first-draft" not in call("next")[1]
    else:
        assert "usage" in call("--help")[1] and call()[0] in (1, 2)    # nothing to do, or not in a repo
