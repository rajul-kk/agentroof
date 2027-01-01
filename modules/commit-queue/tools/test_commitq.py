"""commitq.py: heap order, commit pacing, push every 1-2 commits, quiet hours, failed pushes, watches."""
import json
import os
import random
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.append(str(Path(__file__).resolve().parent))
import commitq as timer  # noqa: E402


@pytest.fixture(autouse=True)
def _private_log(tmp_path, monkeypatch):
    monkeypatch.setattr(timer.eventlog, "LOG", tmp_path / "events.jsonl")
    monkeypatch.setattr(timer, "ROOT", tmp_path)
    monkeypatch.setitem(timer.stackconfig.CFG, "settings", {})


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(timer, "LOG", tmp_path / "timer.log")
    plan = {"repo": "R", "gap_min": [25, 50], "quiet_hours": [1.0, 9.0], "push": [["m", "m"]],
            "commits": [{"msg": f"c{i}", "paths": []} for i in range(10)]}
    (tmp_path / "plan.json").write_text(json.dumps(plan))
    (tmp_path / "state.json").write_text(json.dumps({"next": 0}))
    return tmp_path


class Fake:
    def __init__(self, push_ok=True):
        self.commits, self.pushes, self.push_ok = [], [], push_ok

    def commit(self, repo, c, index):
        self.commits.append(c["msg"])
        return True, "ok"

    def push(self, plan):
        self.pushes.append(len(self.commits))
        return self.push_ok, "ok" if self.push_ok else "FAILED"


def drive(task, fake, start, hours):
    """Run the task at each time it asks for, until `hours` have passed."""
    t, end, fake.times = start, start + timedelta(hours=hours), []
    while t < end:
        n = len(fake.commits)
        nxt = task.run(t, commit=fake.commit, push=fake.push)
        if len(fake.commits) > n:
            fake.times.append(t)
        t = max(nxt, t + timedelta(seconds=1))
    return t


def test_heap_pops_earliest_first():
    h, t0 = timer.Heap(), datetime(2026, 11, 12, 12)

    class T:
        def __init__(self, k):
            self.key = k
    for k, m in (("a", 30), ("b", 5), ("c", 5), ("d", 0)):
        h.add(t0 + timedelta(minutes=m), T(k))
    assert [h.pop()[1].key for _ in range(4)] == ["d", "b", "c", "a"]
    assert not h.keys


def test_commits_are_25_to_50_minutes_apart_and_pushed_every_1_to_4(folder):
    random.seed(1)
    fake, task = Fake(), timer.CommitTask(folder)
    drive(task, fake, datetime(2026, 11, 12, 10), 12)
    assert fake.commits == [f"c{i}" for i in range(10)]
    gaps = [b - a for a, b in zip([0] + fake.pushes, fake.pushes)]
    assert fake.pushes[-1] == 10 and all(1 <= g <= 2 for g in gaps)
    st = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    assert st["unpushed"] == 0 and not st["push_pending"]
    ts = fake.times
    assert all(timedelta(minutes=25) <= b - a <= timedelta(minutes=50) for a, b in zip(ts, ts[1:]))


def test_nothing_happens_in_quiet_hours(folder):
    fake, task = Fake(), timer.CommitTask(folder)
    nxt = task.run(datetime(2026, 11, 12, 2, 30), commit=fake.commit, push=fake.push)
    assert fake.commits == [] and nxt == datetime(2026, 11, 12, 9, 0)


def test_failed_push_is_retried_and_nothing_is_lost(folder):
    fake, task = Fake(push_ok=False), timer.CommitTask(folder)
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8")); plan["commits"] = plan["commits"][:1]
    (folder / "plan.json").write_text(json.dumps(plan))
    t = datetime(2026, 11, 12, 10)
    t = task.run(t, commit=fake.commit, push=fake.push)          # commit c0, push fails
    assert fake.commits == ["c0"] and json.loads((folder / "state.json").read_text(encoding="utf-8"))["unpushed"] == 1
    t = task.run(t, commit=fake.commit, push=fake.push)          # retried
    assert len(fake.pushes) == 2
    fake.push_ok = True
    task.run(t, commit=fake.commit, push=fake.push)
    st = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    assert st["unpushed"] == 0 and fake.commits == ["c0"]


def test_a_folder_locked_by_another_scheduler_is_left_alone(folder):
    held = timer.try_lock(folder / "lock")
    try:
        fake, task = Fake(), timer.CommitTask(folder)
        t = datetime(2026, 11, 12, 10)
        assert task.run(t, commit=fake.commit, push=fake.push) == t + timedelta(minutes=1) and fake.commits == []
    finally:
        held.close()


def test_watch_fires_once_when_its_check_passes(tmp_path, monkeypatch):
    monkeypatch.setattr(timer, "LOG", tmp_path / "timer.log")
    monkeypatch.setattr(timer, "WATCHES", tmp_path / "watches.json")
    flag, out = tmp_path / "flag", tmp_path / "out.txt"
    py = sys.executable
    spec = {"id": "w", "check": [py, "-c", f"import os,sys; sys.exit(0 if os.path.exists(r'{flag}') else 1)"],
            "then": [py, "-c", f"open(r'{out}', 'w').write('ran')"], "every_s": 30}
    (tmp_path / "watches.json").write_text(json.dumps([spec]))
    w, t = timer.WatchTask(spec), datetime(2026, 11, 12, 10)
    assert w.run(t) == t + timedelta(seconds=30)
    flag.write_text("")
    assert w.run(t) is None
    assert "started" in json.loads((tmp_path / "watches.json").read_text(encoding="utf-8"))[0]
    assert [x for x in timer.load_watches() if "started" not in x] == []
    import time
    for _ in range(50):
        if out.exists():
            break
        time.sleep(0.1)
    assert out.read_text(encoding="utf-8") == "ran"


def test_push_gap_h_pushes_on_a_2_to_6_hour_clock_outside_quiet_hours(folder):
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    plan["push_gap_h"] = [2, 6]
    plan["commits"] = [{"msg": f"c{i}", "paths": []} for i in range(40)]
    (folder / "plan.json").write_text(json.dumps(plan))
    random.seed(3)
    fake, task = Fake(), timer.CommitTask(folder)
    pushed_at = []
    real_push = fake.push

    def push(p):
        pushed_at.append(t_now[0])
        return real_push(p)
    t, end, t_now = datetime(2026, 11, 12, 10), datetime(2026, 11, 15, 10), [None]
    while t < end:
        t_now[0] = t
        nxt = task.run(t, commit=fake.commit, push=push)
        assert nxt > t                                  # never asks to run again in the past
        t = nxt
    assert fake.commits == [f"c{i}" for i in range(40)] and fake.pushes[-1] == 40
    assert len(pushed_at) >= 3
    assert all(not timer.quiet(p, [1.0, 9.0]) for p in pushed_at)
    for a, b in zip(pushed_at, pushed_at[1:]):        # 2-6 h apart, or pushed when quiet hours end
        assert b - a >= timedelta(hours=2)
        assert b - a <= timedelta(hours=6) or b.hour == 9
    st = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    assert st["unpushed"] == 0 and not st["push_pending"]


def test_without_push_gap_h_a_plan_keeps_count_based_pushes(folder):
    random.seed(1)
    fake, task = Fake(), timer.CommitTask(folder)
    drive(task, fake, datetime(2026, 11, 12, 10), 12)
    gaps = [b - a for a, b in zip([0] + fake.pushes, fake.pushes)]
    assert all(1 <= g <= 2 for g in gaps)


def clock_plan(folder, n=6, **state):
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    plan["push_gap_h"] = [2, 6]
    plan["commits"] = [{"msg": f"c{i}", "paths": []} for i in range(n)]
    (folder / "plan.json").write_text(json.dumps(plan))
    (folder / "state.json").write_text(json.dumps({"next": 0, **state}))


def test_clock_failed_push_retries_at_commit_pace_and_keeps_every_commit(folder):
    clock_plan(folder)
    random.seed(5)
    fake, task = Fake(push_ok=False), timer.CommitTask(folder)
    t, tries = datetime(2026, 11, 12, 10), []
    while t < datetime(2026, 11, 12, 23):
        n = len(fake.pushes)
        nxt = task.run(t, commit=fake.commit, push=fake.push)
        if len(fake.pushes) > n:
            tries.append(t)
        assert nxt > t
        t = nxt
    assert len(fake.commits) == 6 and tries
    assert all(b - a >= timedelta(minutes=25) for a, b in zip(tries, tries[1:]))   # not every minute
    st = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    assert st["unpushed"] == 6 and st["push_pending"]
    fake.push_ok = True
    while st["unpushed"]:
        t = task.run(t, commit=fake.commit, push=fake.push)
        st = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    assert fake.pushes[-1] == 6


def test_clock_start_pushes_commits_left_unpushed_at_once(folder):
    clock_plan(folder, next=0, unpushed=2, push_pending=True, due="2026-11-12T12:00:00")
    fake, task = Fake(), timer.CommitTask(folder)
    task.run(datetime(2026, 11, 12, 10), commit=fake.commit, push=fake.push)
    assert fake.pushes == [0] and fake.commits == []
    st = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    assert st["unpushed"] == 0 and datetime.fromisoformat(st["push_due"]) >= datetime(2026, 11, 12, 12)


def test_count_mode_drops_a_stale_clock(folder):
    (folder / "state.json").write_text(json.dumps({"next": 0, "push_due": "2026-01-01T00:00:00"}))
    fake = Fake()
    timer.CommitTask(folder).run(datetime(2026, 11, 12, 10), commit=fake.commit, push=fake.push)
    assert "push_due" not in json.loads((folder / "state.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("bad", [4, [2], [6, 2], [0, 3], ["2", "6"]])
def test_push_gap_h_must_be_two_ascending_positive_numbers(bad):
    with pytest.raises(ValueError, match="push_gap_h"):
        timer.push_gap({"push_gap_h": bad})
    assert timer.push_gap({}) is None and timer.push_gap({"push_gap_h": [2, 6]}) == (2, 6)


def test_push_every_sets_how_many_commits_each_push_carries(folder):
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    plan.update(gap_min=[30, 50], push_every=[3, 4], commits=[{"msg": f"c{i}", "paths": []} for i in range(20)])
    (folder / "plan.json").write_text(json.dumps(plan))
    random.seed(2)
    fake, task = Fake(), timer.CommitTask(folder)
    drive(task, fake, datetime(2026, 11, 12, 9), 15)
    gaps = [b - a for a, b in zip([0] + fake.pushes, fake.pushes)]
    assert fake.pushes[-1] == 20 and all(3 <= g <= 4 for g in gaps[:-1]) and 1 <= gaps[-1] <= 4
    ts = fake.times
    assert all(timedelta(minutes=30) <= b - a <= timedelta(minutes=50) for a, b in zip(ts, ts[1:]))


def test_commits_queued_at_the_same_moment_are_all_kept(tmp_path):
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "a.txt").write_text("a", encoding="utf-8")
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"repo": str(repo), "commits": []}), encoding="utf-8")
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    env = dict(os.environ, COMMIT_SCHEDULE=str(tmp_path), EVENTLOG=str(tmp_path / "e.jsonl"), DEVSTACK_CONFIG=str(tmp_path / "config.json"))
    ps = [subprocess.Popen([sys.executable, "-B", timer.__file__, "add", ".", f"m{i}", "a.txt"],
                           stdout=subprocess.DEVNULL, env=env) for i in range(5)]
    assert [p.wait() for p in ps] == [0] * 5
    assert sorted(c["msg"] for c in json.loads(plan.read_text(encoding="utf-8"))["commits"]) == [f"m{i}" for i in range(5)]


def test_a_new_registration_must_name_the_lints_it_was_checked_against(tmp_path, monkeypatch):
    (tmp_path / "architecture-lints.md").write_text("- **A5 Ids.** Text.\n", encoding="utf-8")
    gaps = timer.memlint.registration_gaps
    monkeypatch.setattr(timer.memlint, "registration_gaps", lambda path: gaps(path, tmp_path))
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for gate in ("old", "new"):
        (repo / gate).mkdir()
        (repo / gate / "registration.md").write_text("Bar: 5\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "old/registration.md"], check=True)
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"repo": str(repo), "commits": []}), encoding="utf-8")

    def queue(path):
        try:
            timer.add(".", "m", path)
            return 0, ""
        except SystemExit as exc:
            return 1, str(exc)
    assert queue("old/registration.md")[0] == 0
    rc, said = queue("new/registration.md")
    assert rc == 1 and "no 'Lints checked' part" in said and len(json.loads(plan.read_text(encoding="utf-8"))["commits"]) == 1
    (repo / "new" / "registration.md").write_text("Lints checked: A5 (ids are kept through the join)\n", encoding="utf-8")
    assert queue("new/registration.md")[0] == 0
    (repo / "new" / "registration.md").write_text("Bar: 5\n", encoding="utf-8")
    assert queue("new/registration.md")[0] == 0    # already queued once


def test_a_queued_snapshot_is_committed_as_it_was_and_logged_under_its_task(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for k, v in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
        subprocess.run(["git", "-C", str(repo), "config", k, v], check=True)
    (repo / "a.txt").write_text("first", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "a.txt"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "base"], check=True)
    (tmp_path / "plan.json").write_text(json.dumps({"repo": str(repo), "gap_min": [1, 2], "quiet_hours": [0, 0], "commits": []}))
    monkeypatch.setattr(timer, "lock_held", lambda _: True)                    # no real timer
    monkeypatch.setattr(timer, "LOG", tmp_path / "timer.log")
    monkeypatch.setattr(timer.eventlog, "held_task", lambda: {"task": "fit-curve", "tasks": "D:/p/tasks.json"})
    (repo / "a.txt").write_text("queued", encoding="utf-8")
    timer.add(".", "feat: a", "a.txt")
    (repo / "a.txt").write_text("edited since", encoding="utf-8")
    task = timer.CommitTask(tmp_path)
    task.run(datetime(2026, 11, 12, 10))
    shown = subprocess.run(["git", "-C", str(repo), "show", "HEAD:a.txt"], capture_output=True, text=True, check=True).stdout
    assert shown == "queued" and (repo / "a.txt").read_text(encoding="utf-8") == "edited since"
    events = timer.eventlog.tail(0)
    assert [e["event"] for e in events] == ["owned", "committed", "pushed", "commit-due"]
    assert events[1]["task"] == "fit-curve" and "feat: a" in events[1]["msg"]


def test_add_refuses_what_the_house_rules_forbid(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for name, text in {"a.py": "x = 1", "goals.md": "1.", "b.md": "Generated with Claude"}.items():
        (repo / name).write_text(text, encoding="utf-8")
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"repo": str(repo), "commits": []}), encoding="utf-8")
    timer.append(plan, "see goals.md", ["a.py", "goals.md", "b.md"])                        # every rule is off
    monkeypatch.setitem(timer.stackconfig.CFG, "settings", {"no_ai_credit": True, "private_workflow": True, "reviewed_commits": True})
    for msg, path, why in (("see goals.md", "a.py", "private_workflow"), ("docs: x", "goals.md", "stays out"),
                           ("docs: x", "b.md", "no_ai_credit"), ("fix: x", "a.py", "no review on record")):
        with pytest.raises(SystemExit, match=why):
            timer.append(plan, msg, [path])
    monkeypatch.chdir(repo)
    monkeypatch.setattr(timer.receipts, "LOG", tmp_path / "receipts.jsonl")
    timer.receipts.record("short", ".", ["a.py"], why="one line")
    timer.append(plan, "fix: x", ["a.py"])
    assert len(json.loads(plan.read_text(encoding="utf-8"))["commits"]) == 2


def test_a_path_is_queued_as_git_names_it_and_one_outside_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(timer.receipts, "missing", lambda *_: {})
    repo, plan = tmp_path / "repo", tmp_path / "plan.json"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "d").mkdir()
    (repo / "d" / "a.txt").write_text("a", encoding="utf-8")
    (tmp_path / "out.txt").write_text("a", encoding="utf-8")
    plan.write_text(json.dumps({"repo": str(repo), "commits": []}), encoding="utf-8")
    for path in ("./d/a.txt", str(repo / "d" / "a.txt"), "d/../d/a.txt"):
        timer.add(".", "m", path)
    assert [list(c["blobs"]) for c in json.loads(plan.read_text(encoding="utf-8"))["commits"]] == [["d/a.txt"]] * 3
    for path in ("../out.txt", str(tmp_path / "out.txt"), "rm:../out.txt"):
        with pytest.raises(SystemExit, match="not in"):
            timer.add(".", "m", path)
