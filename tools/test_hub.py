"""A shared task list: two copies of a project on one git repo behave as two computers (rules: shared_tasks.tla)."""
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import hub
import pytest
import taskgraph as tg


def git(where, *args):
    return hub.git(where, "-c", "user.name=t", "-c", "user.email=t@t", *args)


def work(pc, name, text="x"):
    (pc / name).write_text(text)
    git(pc, "add", name)
    git(pc, "commit", "-q", "-m", name)


@pytest.fixture
def pcs(tmp_path, monkeypatch):
    """The shared repo and two computers' copies of a project, task `b` after `a`; the first shared its list."""
    for k in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{k}_NAME", "t")
        monkeypatch.setenv(f"GIT_{k}_EMAIL", "t@t")
    monkeypatch.setattr(tg.eventlog, "emit", lambda *a, **k: None)
    url, one, two = tmp_path / "hub.git", tmp_path / "one", tmp_path / "two"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", url], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", one], check=True)
    work(one, "a.py")
    git(one, "push", "-q", str(url), "main")
    subprocess.run(["git", "clone", "-q", url, two], check=True)
    (one / "tasks.json").write_text(json.dumps({"tasks": {t: {"what": f"task {t}", "deps": d, "status": "todo"}
                                                          for t, d in (("a", []), ("b", ["a"]))}}))
    tg.share(one / "tasks.json", str(url))
    tg.join(two / "tasks.json", str(url))
    return url, one, two


def later(monkeypatch, hours):
    monkeypatch.setattr(hub, "clock", lambda h: datetime.now().astimezone() + timedelta(hours=hours))


def refused(match, fn, *args, **kwargs):
    with pytest.raises(SystemExit, match=match):
        fn(*args, **kwargs)


def test_computers_that_claim_at_once_never_share_a_task(pcs):
    _, one, two = pcs
    cli = [sys.executable, tg.__file__]
    with ThreadPoolExecutor() as pool:
        runs = list(pool.map(lambda x: subprocess.run([*cli, str(x[0] / "tasks.json"), "claim", "a", x[1]], capture_output=True,
                                                      env={**os.environ, "EVENTLOG": str(one / "log")}).returncode,
                             [(one, "x"), (two, "y"), (one, "x"), (two, "y")]))
    assert sorted(map(bool, runs)) == [False, True, True, True]


def test_two_writers_both_get_in_when_they_touch_different_tasks(pcs, monkeypatch):
    _, one, two = pcs
    real, raced = hub.push, []

    def push(*a, **k):
        if not raced:
            raced.append(1)
            tg.add(two / "tasks.json", "third-shared-step", "a step the other computer adds")
        return real(*a, **k)
    monkeypatch.setattr(hub, "push", push)
    tg.claim(one / "tasks.json", "a", "x")
    tasks = tg.load(one / "tasks.json")
    assert tasks["a"]["claim"]["agent"] == "x" and "third-shared-step" in tasks


def test_a_claim_needs_finished_deps_and_only_its_attempt_can_end_it(pcs, monkeypatch):
    _, one, two = pcs
    p, q = one / "tasks.json", two / "tasks.json"
    refused("waits on a", tg.claim, p, "b", "x")
    refused("attempt", tg.finish, p, "a", "done", "x")
    old = tg.claim(p, "a", "same-name")["attempt"]
    refused("already claimed", tg.claim, q, "a", "same-name")
    refused("stale attempt", tg.finish, q, "a", "done", "same-name")
    refused("shared", tg.set_status, q, "a", "done")
    later(monkeypatch, 5)
    new = tg.claim(q, "a", "y")["attempt"]
    refused("claimed by y", tg.finish, p, "a", "done", "same-name", attempt=old)
    tg.finish(q, "a", "done", "y", attempt=new)
    assert tg.claim(p, "b", "x")["agent"] == "x"


def test_a_wrong_computer_clock_takes_nothing(pcs, monkeypatch):
    _, one, two = pcs
    tg.claim(one / "tasks.json", "a", "x")
    monkeypatch.setattr(tg, "now", lambda: datetime.now().astimezone() + timedelta(hours=5))
    refused("claimed by x", tg.claim, two / "tasks.json", "a", "y")


def test_evidence_is_checked_on_the_shared_copy_and_clock(pcs, monkeypatch):
    _, one, two = pcs
    p, q = one / "tasks.json", two / "tasks.json"
    tg.edit_doc(p, lambda d: d["tasks"]["a"].update(acceptance={"pin": "old"}))
    mine = tg.claim(q, "a", "x")["attempt"]
    tg.edit_doc(p, lambda d: d["tasks"]["a"].update(acceptance={"pin": "new"}))
    seen = []
    monkeypatch.setattr(tg, "evidence_state", lambda path, tid, task: seen.append(task["acceptance"]["pin"]) or "valid")
    monkeypatch.setattr(tg, "now", lambda: datetime.now().astimezone() + timedelta(hours=5))
    tg.finish(q, "a", "done", "x", attempt=mine)
    assert seen == ["new"]


def test_an_address_without_a_shared_clock_is_refused(pcs):
    _, one, _ = pcs
    refused("https", tg.join, one / "other.json", "git@github.com:o/r.git")


def test_hand_edits_are_sent_or_refused_never_lost(pcs):
    _, one, two = pcs
    p, q = one / "tasks.json", two / "tasks.json"

    def edit(path, fn):
        doc = tg.load_doc(path)
        fn(doc["tasks"])
        path.write_text(json.dumps(doc))
    edit(p, lambda t: t["b"].update(what="new words"))
    refused("send", tg.claim, p, "a", "x")
    tg.claim(q, "a", "y")
    tg.send(p)
    assert tg.load(p)["b"]["what"] == "new words" and tg.load(p)["a"]["claim"]["agent"] == "y"
    edit(q, lambda t: t["b"].update(what="other words"))
    refused("b: changed on the shared list too", tg.send, q)
    edit(p, lambda t: t["a"].update(status="done"))
    refused("a: use claim", tg.send, p)
    edit(p, lambda t: t["a"].update(status="running") or t["a"].pop("claim"))
    refused("a: use claim", tg.send, p)


def test_a_lost_answer_is_told_from_a_refusal(pcs, monkeypatch):
    _, one, _ = pcs
    real = hub.git

    def cut(repo, *a, **k):
        out = real(repo, *a, **k)
        if a[0] == "push":
            raise hub.Refused("connection reset")
        return out
    monkeypatch.setattr(hub, "git", cut)
    assert tg.claim(one / "tasks.json", "a", "x")["agent"] == "x"
    monkeypatch.setattr(hub, "remote", lambda *a: (_ for _ in ()).throw(hub.Refused("offline")))
    refused("may or may not", tg.add, one / "tasks.json", "third-shared-step", "a step that may be lost")


def test_land_merges_the_newest_main_and_finishes_in_one_step(pcs):
    url, one, two = pcs
    p, q = one / "tasks.json", two / "tasks.json"
    mine = tg.claim(p, "a", "x")["attempt"]
    work(two, "b.py")
    git(two, "push", "-q", str(url), "main")
    refused("nothing to land|does not merge", tg.land, q, "a", "x", mine, two)
    work(one, "c.py")
    done = tg.land(p, "a", "x", mine, one)
    assert git(url, "rev-parse", "main") == done and {"b.py", "c.py"} <= set(git(url, "ls-tree", "--name-only", "main").split())
    assert tg.load(p)["a"]["status"] == "done" and "work/" not in git(url, "for-each-ref")


def test_land_stops_on_a_conflict_uncommitted_work_or_a_lost_task(pcs, monkeypatch):
    url, one, two = pcs
    p, q = one / "tasks.json", two / "tasks.json"
    mine = tg.claim(p, "a", "x")["attempt"]
    work(two, "a.py", "theirs")
    git(two, "push", "-q", str(url), "main")
    (one / "a.py").write_text("ours")
    refused("commit the work", tg.land, p, "a", "x", mine, one)
    git(one, "commit", "-qam", "ours")
    refused("does not merge .a.py", tg.land, p, "a", "x", mine, one)
    assert not git(one, "status", "--porcelain", "--untracked-files=no")
    before = git(url, "rev-parse", "main")
    later(monkeypatch, 5)
    tg.claim(q, "a", "y")
    refused("claimed by y", tg.land, p, "a", "x", mine, one)
    assert git(url, "rev-parse", "main") == before


@pytest.mark.parametrize("why, end", [('Required status check "gate" is failing', "check failed"),
                                      ('Required status check "gate" is expected', "no check result")])
def test_land_leaves_main_alone_until_the_check_passes(pcs, why, end):
    url, one, _ = pcs
    p, before = one / "tasks.json", git(url, "rev-parse", "main")
    hook = url / "hooks" / "update"
    hook.write_text(f"#!/bin/sh\n[ \"$1\" != refs/heads/main ] || {{ echo '{why}' >&2; exit 1; }}\n", newline="\n")
    hook.chmod(0o755)
    mine = tg.claim(p, "a", "x")["attempt"]
    work(one, "c.py")
    refused(end, tg.land, p, "a", "x", mine, one, wait_s=1)
    assert git(url, "rev-parse", "main") == before and tg.load(p)["a"]["claim"]["attempt"] == mine
    hook.unlink()
    assert re.fullmatch("[0-9a-f]{40}", tg.land(p, "a", "x", mine, one))
