"""Tests for the loop tools: each against a case whose answer is known by hand."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
import questions

sys.path.append(str(Path(__file__).resolve().parent))
import codegraph  # noqa: E402
import eventlog  # noqa: E402
import gitguard  # noqa: E402
import hooks  # noqa: E402
import learn  # noqa: E402
import memlint  # noqa: E402
import proc  # noqa: E402
import receipts  # noqa: E402
import slots  # noqa: E402
import stackconfig  # noqa: E402
import stalelock  # noqa: E402
from stalelock import lock_held, try_lock  # noqa: E402
import ambitions  # noqa: E402
import taskgraph  # noqa: E402


@pytest.fixture(autouse=True)
def _learn_log(tmp_path, monkeypatch):
    monkeypatch.setitem(eventlog.CFG, "notify", [])
    monkeypatch.setitem(eventlog.CFG, "quiet_hours", [])
    monkeypatch.setattr(learn, "LOG", tmp_path / "learning.jsonl")
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "events.jsonl")


# ---- 1 task graph ----
def tasks():
    return {"a": {"deps": [], "status": "done"}, "b": {"deps": ["a"]}, "c": {"deps": ["b"]},
            "d": {"deps": ["c", "x"]}, "x": {"deps": [], "status": "running"}}


def test_free_tasks_that_hold_up_the_most_others_come_first(tmp_path, capsys):
    p = tmp_path / "tasks.json"
    t = {"lone": {}, "one": {}, "two": {}, "also-lone": {}, "after-one": {"deps": ["one"]},
         "after-two": {"deps": ["two"]}, "last": {"deps": ["after-two"]}}
    p.write_text(json.dumps({"tasks": t}), encoding="utf-8")
    taskgraph.main([str(p), "next"])
    assert [x.split()[0] for x in capsys.readouterr().out.splitlines()] == ["two", "one", "lone", "also-lone"]


def test_ready_and_bottlenecks():
    t = tasks()
    assert taskgraph.ready(t) == ["b"] and taskgraph.check(t) == []
    waits, holds = taskgraph.blocked(t)
    assert waits == {"c": ["b"], "d": ["c", "x"]}
    assert holds["b"] == 2 and holds["c"] == 1 and holds["x"] == 1        # b holds up c and (through c) d


def test_plan_waves_and_shared_resources():
    t = tasks()
    t["b"]["uses"] = t["x"]["uses"] = ["heavy"]
    t["y"] = {"deps": ["gone"]}
    t["gone"] = {"deps": [], "status": "dropped"}
    waves, stuck = taskgraph.waves(t)
    assert waves == [["b", "x"], ["c"], ["d"]] and stuck == ["y"]       # running x starts in wave 1 beside b
    assert taskgraph.clashes(t, waves[0]) == {"heavy": ["b", "x"]}       # same resource: not in parallel


def test_cycles_and_unknown_deps_are_reported():
    t = tasks()
    t["a"]["deps"] = ["c"]
    t["b"]["deps"].append("nope")
    bad = taskgraph.check(t)
    assert any(b.startswith("cycle") for b in bad) and any("unknown dep nope" in b for b in bad)


# ---- 2 code graph ----
@pytest.fixture
def repo(tmp_path):
    def g(*a):
        subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True)
    g("init", "-q")
    g("config", "user.email", "t@t")
    g("config", "user.name", "t")
    p = tmp_path / "pkg"
    p.mkdir()
    (p / "__init__.py").write_text("")
    (p / "core.py").write_text("X = 1\n")
    (p / "user.py").write_text("from .core import X\n")
    (p / "copy_a.py").write_text("Y = 1\n")
    (p / "copy_b.py").write_text("Y = 1\n")
    g("add", ".")
    g("commit", "-qm", "init")
    for i in range(4):                     # copy_a and copy_b always change together, with no import
        (p / "copy_a.py").write_text(f"Y = {i}\n")
        (p / "copy_b.py").write_text(f"Y = {i}\n")
        (p / "core.py").write_text(f"X = {i}\n")
        g("commit", "-qam", f"c{i}")
    for i in range(3):                     # user.py changes alone
        (p / "user.py").write_text(f"from .core import X\nZ = {i}\n")
        g("commit", "-qam", f"u{i}")
    return tmp_path


def test_hidden_needless_and_volatile_links(repo):
    r = codegraph.analyse(repo, ["pkg"])
    pairs = {(h["a"], h["b"]) for h in r["hidden"]}
    assert ("pkg/copy_a.py", "pkg/copy_b.py") in pairs
    assert ("pkg/core.py", "pkg/user.py") in {(n["a"], n["b"]) for n in r["needless"]}     # 1 shared commit of 4
    assert codegraph.analyse(repo, ["pkg"], shared=1)["needless"] == []                    # a shared module is left out
    assert r["imports"]["pkg/user.py"] == ["pkg/core.py"] and r["cycles"] == []
    t0 = time.perf_counter()
    assert codegraph.analyse(repo, ["pkg"]) == r                  # cached
    assert time.perf_counter() - t0 < 1.0


def test_untangle_receipt_records_graph_counts_before_and_after(repo, tmp_path, monkeypatch):
    before = codegraph.counts(repo, "HEAD")
    assert before["files"] == 5 and before["eager_cycles"] == 0 and before["hidden"] >= 1
    (repo / "pkg" / "core.py").write_text("from .user import Z\nX = 1\n")      # core <-> user: a new eager cycle
    (repo / "pkg" / "éxtra.py").write_text("")                                 # new, untracked: still counted
    after = codegraph.counts(repo)
    assert after["files"] == 6 and after["eager_cycles"] == 1 and codegraph.counts(repo, "HEAD") == before
    monkeypatch.chdir(repo)
    log = tmp_path / "r.jsonl"
    assert receipts.record("untangle", repo, ["pkg/core.py"], log=log)["graph"] == {"before": before, "after": after}
    assert "graph" not in receipts.record("review", repo, ["pkg/core.py"], log=log)
    empty = repo / "empty"
    empty.mkdir()
    subprocess.run(["git", "init", "-q", str(empty)], check=True)
    assert set(receipts.graph(empty)) == {"error"}                             # no commit to compare with
    (empty / "README").write_text("x")
    subprocess.run(["git", "-C", str(empty), "-c", "user.name=t", "-c", "user.email=t@t", "add", "."], check=True)
    subprocess.run(["git", "-C", str(empty), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"],
                   check=True)
    (empty / "__init__.py").write_text("")
    (empty / "m.py").write_text(f"import {empty.name}\n")          # a root package importing itself by name
    g = receipts.graph(empty)
    assert g["before"]["files"] == 0 and (g["after"]["files"], g["after"]["edges"]) == (2, 1)


# ---- 4 event log ----
def test_events_survive_a_reader_at_rotation_and_atomic_writes_wait_for_one(tmp_path):
    log, doc = tmp_path / "events.jsonl", tmp_path / "doc.json"
    log.write_text("x" * eventlog.ROTATE_BYTES + chr(10), encoding="utf-8")
    with open(log, "rb"):
        eventlog.emit("j", "end", log=log)
    assert eventlog.tail(1, log)[0]["job"] == "j"
    doc.write_text("old", encoding="utf-8")
    reader = open(doc, "rb")  # noqa: SIM115
    threading.Timer(0.2, reader.close).start()
    taskgraph.write_atomic(doc, "new")
    assert doc.read_text(encoding="utf-8") == "new"


def test_two_writers_at_the_size_limit_rotate_once(tmp_path, monkeypatch):
    log, old = tmp_path / "events.jsonl", tmp_path / "events.1.jsonl"
    log.write_text("x" * eventlog.ROTATE_BYTES + chr(10), encoding="utf-8")
    real = os.replace

    def another_writer_first(path):
        real(log, old)
        log.write_text("{}" + chr(10), encoding="utf-8")
        return try_lock(path)
    monkeypatch.setattr(stalelock, "try_lock", another_writer_first)
    eventlog.emit("j", "x", log=log)
    assert old.stat().st_size > eventlog.ROTATE_BYTES and len(log.read_text(encoding="utf-8").splitlines()) == 2


def test_events_state_and_rotation(tmp_path, monkeypatch):
    log = tmp_path / "ev.jsonl"
    eventlog.emit("g1", "start", log=log, kit="ihp")
    eventlog.emit("g2", "start", log=log)
    eventlog.emit("g1", "end", log=log, ok=True)
    s = eventlog.state(log)
    assert s["g1"]["event"] == "end" and s["g1"]["ok"] is True and s["g2"]["event"] == "start"
    monkeypatch.setattr(eventlog, "ROTATE_BYTES", 10)
    eventlog.emit("g3", "x", log=log)
    assert (tmp_path / "ev.1.jsonl").exists() and list(eventlog.state(log)) == ["g3"]


# ---- 5 slots ----
def test_decide_rules():
    live = [dict(cls="heavy", ram_gb=6.0)]
    assert slots.decide("heavy", 1, live, 15.7, 8, False)[0] is False                 # one heavy at a time
    assert slots.decide("medium", 1, live, 15.7, 3.5, False)[0] is False              # heavy runs, < 4 GB free
    assert slots.decide("medium", 1, live, 15.7, 5.0, False)[0] is True
    assert slots.decide("medium", 6, live, 15.7, 9.0, False)[0] is False              # 6 + 6 > 11.7 budget
    assert slots.decide("light", 0.5, [], 15.7, 2.0, False)[0] is False               # free < 0.5 + 2
    assert slots.decide("heavy", 1, [], 15.7, 9.0, True)[0] is False                  # older heavy lock held


def test_acquire_release_and_heavy_dir(tmp_path):
    mem = lambda: (15.7, 9.0)                                                         # noqa: E731
    sid, why = slots.acquire("job", "heavy", 3, 60, pid=None, root=tmp_path, mem=mem)
    assert sid and (tmp_path / "heavy" / "owner.txt").exists()
    assert slots.acquire("job2", "heavy", 1, 60, root=tmp_path, mem=mem)[0] is None
    assert slots.release(sid, root=tmp_path) and not (tmp_path / "heavy").exists()


def test_stale_holders_are_dropped(tmp_path, monkeypatch):
    (tmp_path / "slots").mkdir()
    old = dict(id="old", job="j", cls="medium", ram_gb=1, expected_min=1, pid=None,
               start=(datetime.now() - timedelta(minutes=5)).isoformat(timespec="seconds"))
    dead = dict(old, id="dead", pid=999999, start=datetime.now().isoformat(timespec="seconds"))
    for h in (old, dead):
        (tmp_path / "slots" / f"{h['id']}.json").write_text(json.dumps(h))
    late = dict(old, id="late", pid=999999)
    (tmp_path / "slots" / "late.json").write_text(json.dumps(late))
    assert {h["id"]: h["stale"] for h in slots.holders(tmp_path, prune=False)} == {
        "old": "overdue", "dead": "process gone", "late": "process gone"}
    timed = []
    monkeypatch.setattr(slots, "_record_timing", lambda h, now: timed.append(h["id"]))
    assert slots.holders(tmp_path) == [] and timed == ["old"]                     # when a dead one ended is unknown


def test_a_tick_with_nothing_queued_clears_a_dead_holder(tmp_path):
    (tmp_path / "slots").mkdir()
    dead = dict(id="dead", job="j", cls="medium", ram_gb=1, expected_min=30, pid=999999,
                start=datetime.now().isoformat(timespec="seconds"))
    (tmp_path / "slots" / "dead.json").write_text(json.dumps(dead))
    assert slots.tick(tmp_path, lambda: (15.7, 12.0)) == []
    assert not (tmp_path / "slots" / "dead.json").exists()


def test_a_grant_whose_tick_died_before_the_ticket_write_is_adopted(tmp_path, monkeypatch):
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "ev.jsonl")
    mem = lambda: (15.7, 12.0)
    t = slots.request("a", "heavy", 1, 30, os.getpid(), root=tmp_path, mem=mem)[0]
    real = slots._write

    def die(*_a):
        raise SystemExit("tick process killed")      # the slot is written, the ticket is not (P2 admission d1-417)
    monkeypatch.setattr(slots, "_write", die)
    with pytest.raises(SystemExit):
        slots.tick(tmp_path, mem)
    monkeypatch.setattr(slots, "_write", real)
    assert slots.wait(t, timeout_min=0, poll_s=0, root=tmp_path, mem=mem) == t
    assert [h["id"] for h in slots.holders(tmp_path)] == [t]


def test_an_adopted_heavy_grant_gets_its_owner_record_so_release_frees_the_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "ev.jsonl")
    mem = lambda: (15.7, 12.0)
    t = slots.request("h", "heavy", 1, 30, os.getpid(), root=tmp_path, mem=mem)[0]
    with monkeypatch.context() as m, pytest.raises(SystemExit):
        m.setattr(slots, "write_owner", lambda *_a: (_ for _ in ()).throw(SystemExit("killed after the dir")))
        slots.tick(tmp_path, mem)
    assert (tmp_path / "heavy").is_dir() and not (tmp_path / "heavy" / "owner.txt").exists()
    (tmp_path / "heavy" / "owner.txt").write_text("")              # or a crash left it empty
    assert slots.wait(t, timeout_min=0, poll_s=0, root=tmp_path, mem=mem) == t
    slots.release(t, root=tmp_path)
    assert not (tmp_path / "heavy").exists()


def test_adoption_comes_before_admission_order_and_needs_a_valid_matching_holder(tmp_path, monkeypatch):
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "ev.jsonl")
    me, mem = os.getpid(), (lambda: (15.7, 12.0))
    big = slots.request("big", "heavy", 9, 30, me, root=tmp_path, mem=mem)[0]
    small = slots.request("small", "light", 1, 30, me, root=tmp_path, mem=mem)[0]
    slots.acquire("small", "light", 1, 30, me, root=tmp_path, mem=mem, from_queue=True, sid=small)   # dead tick's grant
    (tmp_path / "slots" / f"{big}.json").write_text("{trunc")        # half a record: never adopted
    granted = dict(slots.tick(tmp_path, lambda: (15.7, 3.0)))   # big is short of RAM and stops the ordered pass
    assert granted == {small: small} and not slots.waiting(tmp_path)[0].get("sid")


def test_queue_grants_in_request_order(tmp_path, monkeypatch):
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "ev.jsonl")
    me, low, high = os.getpid(), (lambda: (15.7, 2.0)), (lambda: (15.7, 12.0))
    a, b, c = (slots.request(j, cls, gb, 30, me, root=tmp_path, mem=high)[0]
               for j, cls, gb in (("a", "medium", 4), ("b", "light", 0.5), ("c", "medium", 6)))
    assert slots.tick(tmp_path, low) == []                     # nothing fits
    direct = ("direct", "light", 0.5, 30, me)                     # a wrapper polling slots.acquire with its pid
    assert slots.acquire(*direct, root=tmp_path, mem=low) == (None, "queued: 4 of 4")
    d = slots.waiting(tmp_path)[-1]["id"]
    assert [t for t, _ in slots.tick(tmp_path, high)] == [a, b]  # c: 12 - 4.5 granted < 6 + 2 margin
    assert [t["id"] for t in slots.waiting(tmp_path)] == [c, d]
    assert slots.wait(a, root=tmp_path, mem=low) and not (tmp_path / "queue" / f"{a}.json").exists()
    assert slots.wait(c, timeout_min=0, root=tmp_path, mem=low) is None
    assert slots.acquire("no-pid", "light", 0.5, 30, root=tmp_path, mem=low)[0] is None  # d is still ahead
    assert slots.acquire(*direct, root=tmp_path, mem=high)[0] and slots.waiting(tmp_path) == []
    assert eventlog.state(tmp_path / "ev.jsonl")["a"]["event"] == "granted"


def test_wait_can_keep_its_place_past_the_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "ev.jsonl")
    low = lambda: (15.7, 1.0)
    t = slots.request("j", "medium", 4, 30, os.getpid(), root=tmp_path, mem=low)[0]
    assert slots.wait(t, timeout_min=0, poll_s=0, root=tmp_path, mem=low, withdraw=False) is None
    assert [w["id"] for w in slots.waiting(tmp_path)] == [t]


def test_backfill_only_jobs_that_end_before_the_starved_head_fits(tmp_path, monkeypatch):
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "ev.jsonl")
    me, mem = os.getpid(), (lambda: (15.7, 7.0))
    slots.acquire("run", "medium", 4, 60, me, root=tmp_path, mem=lambda: (15.7, 12.0))   # ends in about 60 min
    head = slots.request("head", "medium", 6, 30, me, root=tmp_path, mem=mem)[0]     # fits once "run" ends
    slots.request("long", "light", 1, 90, me, root=tmp_path, mem=mem)
    short = slots.request("short", "light", 1, 40, me, root=tmp_path, mem=mem)[0]
    assert slots.tick(tmp_path, mem) == [(short, short)]                              # long would delay head
    assert eventlog.state(tmp_path / "ev.jsonl")["short"]["backfill"] == head
    late = slots.request("late", "light", 1, 40, me, root=tmp_path, mem=mem)[0]
    file = tmp_path / "queue" / f"{head}.json"
    asked = json.loads(file.read_text(encoding="utf-8"))
    file.write_text(json.dumps({**asked, "t": asked["t"] - int(31 * 60e9)}), encoding="utf-8")
    monkeypatch.setattr(slots, "BACKFILL_STOP_MIN", 0)                                # head has waited too long
    assert slots.tick(tmp_path, mem) == [] and late in [w["id"] for w in slots.waiting(tmp_path)]
    monkeypatch.setattr(slots, "BACKFILL_STOP_MIN", 60)
    assert slots.tick(tmp_path, lambda: (15.7, 1.0)) == []                            # nothing fits


def test_jobs_that_fit_run_while_programs_outside_the_queue_hold_what_the_first_needs(tmp_path):
    me, mem = os.getpid(), (lambda: (15.7, 3.4))
    big = slots.request("big", "medium", 3.6, 540, me, root=tmp_path, mem=mem)[0]
    small = slots.request("small", "light", 0.9, 700, me, root=tmp_path, mem=mem)[0]
    file = tmp_path / "queue" / f"{big}.json"
    asked = json.loads(file.read_text(encoding="utf-8"))
    file.write_text(json.dumps({**asked, "t": asked["t"] - int(600 * 60e9)}), encoding="utf-8")
    assert slots.tick(tmp_path, mem) == [(small, small)]


@pytest.mark.parametrize("order, line", [("mixed", ["quick", "urgent", "first", "long"]), ("arrival", ["urgent", "first", "long", "quick"]),
                                         ("shortest", ["quick", "urgent", "first", "long"])])
def test_whose_turn_it_is(tmp_path, monkeypatch, order, line):
    me, mem = os.getpid(), (lambda: (15.7, 1.0))
    for job, minutes, priority in (("first", 60, None), ("long", 300, None), ("quick", 5, None), ("urgent", 70, "high")):
        slots.request(job, "light", 1, minutes, me, root=tmp_path, mem=mem, priority=priority)
    monkeypatch.setitem(stackconfig.CFG, "settings", {"queue_order": order})
    got = [t["job"] for t in slots.waiting(tmp_path)]
    assert got == line


def test_a_project_setting_wins_over_the_machines_and_a_bad_one_is_named(tmp_path, monkeypatch):
    shop = tmp_path / "shop" / "src"
    shop.mkdir(parents=True)
    monkeypatch.setitem(stackconfig.CFG, "settings", {"priority": "low", "rooms": "maybe"})
    monkeypatch.setitem(stackconfig.CFG, "projects", {(tmp_path / "shop").as_posix(): {"priority": "high", "loop": {"triage": False}}})
    assert stackconfig.setting("priority", shop) == "high" and stackconfig.setting("priority", tmp_path) == "low"
    assert stackconfig.loop_steps(stackconfig.of_project(shop))["triage"] is False and stackconfig.loop_steps(stackconfig.of_project(tmp_path))["triage"]
    assert stackconfig.setting("rooms", shop) is True and "settings.rooms: expected true or false" in stackconfig.settings_problem(stackconfig.CFG)
    assert "no such setting here" in stackconfig.settings_problem({"projects": {"x": {"queue_order": "arrival"}}})


def test_queue_full_class_drops_dead_and_impossible(tmp_path, monkeypatch):
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "ev.jsonl")
    me, mem = os.getpid(), (lambda: (15.7, 12.0))
    dead = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True)
    first = slots.request("h1", "heavy", 2, 30, me, root=tmp_path, mem=mem)[0]
    gone = slots.request("gone", "medium", 1, 30, int(dead.stdout), root=tmp_path, mem=mem)[0]
    second = slots.request("h2", "heavy", 2, 30, me, root=tmp_path, mem=mem)[0]
    light = slots.request("l", "light", 1, 30, me, root=tmp_path, mem=mem)[0]
    granted = [t for t, _ in slots.tick(tmp_path, mem)]
    assert granted == [first, light] and gone not in [t["id"] for t in slots._tickets(tmp_path)]
    assert [t["id"] for t in slots.waiting(tmp_path)] == [second]  # the heavy class is full, not the RAM
    assert slots.request("big", "heavy", 15, 30, me, root=tmp_path, mem=mem)[0] is None
    assert slots.request("x", "huge", 1, 30, me, root=tmp_path, mem=mem)[0] is None


def test_queue_counts_new_grants_across_waiters(tmp_path, monkeypatch):
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "ev.jsonl")
    me, mem = os.getpid(), (lambda: (15.7, 7.0))   # the OS figure stays at 7 GB until the jobs allocate
    a, b = (slots.request(j, "medium", 4, 30, me, root=tmp_path, mem=mem)[0] for j in "ab")
    assert [t for t, _ in slots.tick(tmp_path, mem)] == [a]
    assert slots.tick(tmp_path, mem) == []      # b's own waiter: a still counts against the 7 GB


def test_wait_polls_on_through_a_busy_queue_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "ev.jsonl")
    mem, real, calls = (lambda: (15.7, 12.0)), slots.tick, []

    def lock_left_by_a_killed_waiter_once(*args):
        calls.append(1)
        if len(calls) == 1:
            raise TimeoutError("slots mutex busy for 15 s")
        return real(*args)
    monkeypatch.setattr(slots, "tick", lock_left_by_a_killed_waiter_once)
    t = slots.request("j", "light", 1, 30, os.getpid(), root=tmp_path, mem=mem)[0]
    assert slots.wait(t, timeout_min=1, poll_s=0, root=tmp_path, mem=mem)


def test_queue_keeps_order_within_a_full_class(tmp_path, monkeypatch):
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "ev.jsonl")
    me, mem = os.getpid(), (lambda: (15.7, 12.0))
    held = [slots.acquire(f"m{i}", "medium", 1, 30, me, root=tmp_path, mem=mem)[0] for i in range(2)]
    a, b = (slots.request(j, "medium", 1, 30, me, root=tmp_path, mem=mem)[0] for j in "ab")
    real, calls = slots.holders, []

    def release_after_class_check(*args, **kw):
        out = real(*args, **kw)
        calls.append(1)
        if len(calls) == 3:                            # 1: tick's prune, 2: inside a's acquire, 3: tick sees the class full
            slots.release(held.pop(), root=tmp_path)   # a medium job ends before b is examined
        return out
    monkeypatch.setattr(slots, "holders", release_after_class_check)
    assert slots.tick(tmp_path, mem) == [] and [t["id"] for t in slots.waiting(tmp_path)] == [a, b]
    assert [t for t, _ in slots.tick(tmp_path, mem)] == [a]


def test_os_calls_are_fast():
    t0 = time.perf_counter()
    total, free = slots.memory_gb()
    alive = slots.pid_alive(__import__("os").getpid())
    assert total > 1 and 0 < free <= total and alive is True and time.perf_counter() - t0 < 0.1


# ---- loop status ----
def test_loop_status_sections(tmp_path, monkeypatch):
    import loop
    tj = tmp_path / "tasks.json"
    tj.write_text(json.dumps({"tasks": {"a": {"deps": [], "owner": "student", "what": "pick"},
                                        "b": {"deps": ["a"]}, "c": {"deps": []},
                                        "d": {"deps": [], "owner": "owner", "what": "sign"}}}))
    sched = tmp_path / "sched"
    sched.mkdir()
    (sched / "plan.json").write_text(json.dumps({"repo": "X:/r/proj", "gap_min": [1, 2], "commits": [{}, {}]}))
    (sched / "state.json").write_text(json.dumps({"next": 1, "due": "2026-01-01T00:00:00", "unpushed": 1}))
    (sched / "watches.json").write_text(json.dumps([{"id": "w", "started": "t", "pid": 1}]))
    monkeypatch.setattr(loop, "SCHED", sched)
    log = tmp_path / "ev.jsonl"
    eventlog.emit("job1", "start", log=log)
    eventlog.emit("timer:x", "commit", log=log)
    t = loop.tasks_section(tj)
    assert t["student"] == ["a: (not sorted) pick", "d: (not sorted) sign"] and t["agent"] == ["c: "] and t["bottlenecks"] == [("a", 1)]
    assert list(loop.owner_tasks(tj).values()) == [f"{tmp_path}: a: pick", f"{tmp_path}: d: sign"]
    assert list(loop.jobs_section(log)) == ["job1"]
    tm = loop.timer_section(sched)
    assert tm["alive"] is False and tm["folders"]["proj"] == dict(done="1/2", due="2026-01-01T00:00:00", unpushed=1)
    assert loop.watches_section(sched)[0]["state"].startswith("fired")
    m = loop.machine_section(root=tmp_path, mem=lambda: (16.0, 8.0), disk=lambda: {"D": 0.0})
    assert m["heavy"] is None and m["free_gb"] == 8.0 and m["disk_free_gb"] == {"D": 0.0}
    assert loop.machine_section(root=tmp_path, commit=lambda: (30.0, 31.0), top=lambda: [("x", 2, 3.0)])["commit_gb"] == (30.0, 31.0)
    assert slots.disks(("D:/",), usage=lambda d: slots.shutil._ntuple_diskusage(10, 7, 3 * 2**30)) == {"D:": 3.0}


def test_status_lists_only_jobs_that_need_a_look_and_what_uses_memory(capsys):
    import loop
    now = datetime.now().isoformat()
    loop.show({"tasks": {"error": "x"}, "memory": {"error": "x"}, "tidy": ["notes too long"], "jobs": {
        "good": {"t": now, "event": "end", "rc": "0"}, "bad": {"t": now, "event": "end", "rc": "1"},
        "runs": {"t": now, "event": "start"}, "ancient": {"t": "2020-01-01T00:00:00", "event": "end", "rc": "1"}},
        "machine": {"free_gb": 1, "total_gb": 2, "heavy": None, "slots": [], "queue": [], "commit_gb": (30.0, 31.7),
                    "top": [("web", 3, 2.5), ("vm", 1, 1.0)]}})
    out = capsys.readouterr().out
    assert "  bad:" in out and "  runs:" in out and "good:" not in out and "ancient:" not in out and "and 2 that ended well" in out
    assert "most memory: web x3 2.5 GB, vm 1.0 GB; Windows has promised 30.0 of the 31.7 GB it can" in out
    assert "tidy:\n  notes too long" in out


def test_processes_are_added_up_by_program_and_followed_from_their_parent():
    def listing(*a, **k):
        return subprocess.CompletedProcess(a, 0, stdout="7 1 1048576 /usr/bin/my app\n 8 7 2097152 /usr/bin/my app\n  9 1 10 sh\n")
    rows = proc.processes(listing, nt=False)
    assert proc.by_program(rows, 1) == [("my app", 2, 3.0)] and proc.tree(7, rows) == {7, 8}
    live = {r[0]: r for r in proc.processes()}
    assert os.getpid() in proc.tree(os.getppid(), live.values())
    assert "py" in live[os.getpid()][2].lower() and 0.005 < live[os.getpid()][3] < 8


@pytest.mark.skipif(os.name != "nt", reason="only Windows refuses memory once all of it is promised")
def test_free_memory_is_at_most_what_windows_can_still_promise(monkeypatch):
    low = slots._MEM(ullTotalPhys=16 * 2**30, ullAvailPhys=8 * 2**30, ullTotalPageFile=32 * 2**30, ullAvailPageFile=2**30)
    monkeypatch.setattr(slots, "_windows_memory", lambda: low)
    assert slots.memory_gb() == (16.0, 1.0) and slots.commit_gb() == (31.0, 32.0)


def test_status_leaves_out_commit_queue_sections_without_the_module(monkeypatch, capsys):
    import loop
    monkeypatch.setattr(loop, "SECTIONS", [(n, lambda a: {"error": "x"}) for n in ("tasks", "jobs", "machine", "timer",
                                                                                   "watches", "memory", "skills")])
    monkeypatch.setitem(loop.CFG, "modules", [])
    r = loop.status(None)
    assert "timer" not in r and "watches" not in r and "tasks" in r
    loop.show(r)
    assert "timer:" not in capsys.readouterr().out
    monkeypatch.setitem(loop.CFG, "modules", ["commit-queue"])
    assert "timer" in loop.status(None)


def test_status_shows_unmerged_work_and_standing_rules_to_a_new_session(tmp_path, monkeypatch, capsys):
    import loop
    repo, tree = tmp_path / "repo", tmp_path / "tree"
    repo.mkdir()

    def git(cwd, *args, **env):
        subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True,
                       capture_output=True, env={**os.environ, **env})
    git(repo, "init", "-q", "-b", "main")
    git(repo, "commit", "-q", "--allow-empty", "-m", "start")
    git(repo, "branch", "merged")
    git(repo, "checkout", "-q", "-b", "old")
    git(repo, "commit", "-q", "--allow-empty", "-m", "old work", GIT_COMMITTER_DATE="2020-01-01T00:00:00")
    git(repo, "checkout", "-q", "main")
    assert loop.loose_ends(repo) == [] and loop.standing_rules(repo) == []
    git(repo, "worktree", "add", "-q", "-b", "prices", str(tree))
    git(tree, "commit", "-q", "--allow-empty", "-m", "Add prices")
    (tree / "half.py").write_text("x")
    ends = loop.loose_ends(repo)
    assert len(ends) == 2 and ends[0].startswith("branch prices, ") and ": Add prices (" in ends[0] and ends[1].endswith("tree: 1 uncommitted")
    git(repo, "commit", "-q", "--allow-empty", "-m", "main moves on")
    assert loop.loose_ends(tree) == []
    git(repo, "branch", "joins", "prices")
    assert loop.loose_ends(repo, most=1)[1:] == ["and 1 more"]
    git(repo, "branch", "-D", "joins")
    run = loop.git

    def slow(cwd, *args):
        if args[0] == "status":
            raise subprocess.TimeoutExpired("git", 2)
        return run(cwd, *args)
    with monkeypatch.context() as m:
        m.setattr(loop, "git", slow)
        assert ["prices" in e for e in loop.loose_ends(repo)] == [True, False] and "not checked" in loop.loose_ends(repo)[1]
    (repo / "decisions.md").write_text(
        "| id | date | who | decision | why | evidence | supersedes |\n|---|---|---|---|---|---|---|\n"
        "| D1 | d | owner | Standing: names \\| 30 | w | test_names | - |\n"
        "| D2 | d | owner | Standing: monthly commands take `--csv` | w |  | - |\n"
        "| D3 | d | lead | once only | w | after D2 | - |\n| D4 | d | owner | any name | w | e | D1 |\n"
        "| D5 | d | owner | **Standing:** no network | w | e | -\n| D6 | d | owner | Standing: `a|b` | w | e | - |\n")
    rules = loop.standing_rules(tree)
    assert rules[:2] == ["D2: monthly commands take `--csv` [no check yet]", "D5: no network [e]"]
    assert len(rules) == 3 and "D6" in rules[2] and "needs 7 columns" in rules[2]
    monkeypatch.chdir(repo)
    monkeypatch.setattr(loop, "SECTIONS", [s for s in loop.SECTIONS if s[0] in ("standing", "loose_ends")])
    loop.show({**{n: {"error": "x"} for n in ("tasks", "jobs", "machine", "memory")}, **loop.status(None)})
    out = capsys.readouterr().out
    assert "  D2: monthly" in out and "  branch prices, " in out
    monkeypatch.chdir(tmp_path)
    assert loop.loose_ends() == [] and loop.standing_rules() == []


def test_lock_held_sees_another_holder(tmp_path):
    from stalelock import lock_held
    p = tmp_path / "x.lock"
    p.write_text("")
    assert lock_held(p) is False
    take = ("import msvcrt;f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)" if os.name == "nt" else
            "import fcntl;fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)")
    holder = subprocess.Popen([sys.executable, "-c", (
        f"import sys,time;f=open(sys.argv[1],'a+');{take};print('ok',flush=True);time.sleep(30)"), str(p)],
        stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "ok" and lock_held(p) is True
    finally:
        holder.kill()


# ---- the command lines themselves (the tests above call functions) ----
@pytest.mark.parametrize("argv", [["taskgraph.py", "{tj}", "next"], ["taskgraph.py", "{tj}", "blocked"],
                                  ["taskgraph.py", "{tj}", "check"], ["eventlog.py", "state"],
                                  ["eventlog.py", "emit", "j", "e", "k=v"], ["slots.py", "status"],
                                  ["loop.py", "status", "--tasks", "{tj}"], ["loop.py", "status", "--tasks", "{tj}", "--json"],
                                  ["codegraph.py", "{repo}", "--paths", "pkg"]])
def test_cli_runs(argv, tmp_path, repo):
    tj = tmp_path / "tasks.json"
    tj.write_text(json.dumps({"tasks": {"a": {"deps": []}}}))
    env = dict(__import__("os").environ, EVENTLOG=str(tmp_path / "ev.jsonl"), SLOTS_DIR=str(tmp_path / "locks"))
    args = [a.format(tj=tj, repo=repo) for a in argv]
    r = subprocess.run([sys.executable, str(Path(__file__).parent / args[0]), *args[1:]], capture_output=True,
                       text=True, env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip()


# ---- 7 step receipts ----
def test_short_loop_receipt_covers_only_the_reviewed_content(repo, tmp_path, monkeypatch):
    log = tmp_path / "receipts.jsonl"
    monkeypatch.setattr(receipts, "LOG", log)
    monkeypatch.setattr(receipts.stackconfig, "CFG", {})
    monkeypatch.chdir(repo)
    for name in ("small.py", "other.py"):
        (repo / name).write_text("x = 1\n", encoding="utf-8")
    receipts.main(["short", "one constant", "small.py"])
    now = {p: receipts.blob(repo, p) for p in ("small.py", "other.py")}
    assert receipts.missing(repo, now, log=log) == {"other.py": list(receipts.STEPS)}
    (repo / "small.py").write_text("x = 2\n", encoding="utf-8")
    edited = {"small.py": receipts.blob(repo, "small.py")}
    assert receipts.missing(repo, edited, log=log) == {"small.py": list(receipts.STEPS)}
    monkeypatch.setattr(receipts.stackconfig, "CFG", {"loop": {"last_review": False}})
    assert receipts.missing(repo, edited, log=log) == {"small.py": ["review", "untangle"]}
    with pytest.raises(SystemExit):
        receipts.main(["short", "small.py"])


@pytest.mark.skipif(os.name != "nt", reason="a junction is Windows' folder link")
def test_a_path_through_a_folder_link_is_the_repos_own(repo, tmp_path):
    import _winapi
    _winapi.CreateJunction(str(repo), str(tmp_path / "link"))
    assert receipts.in_repo(repo, tmp_path / "link" / "a.py") == receipts.in_repo(tmp_path / "link", repo / "a.py") == "a.py"


def test_receipts_follow_content(repo, tmp_path, monkeypatch):
    log, f = tmp_path / "r.jsonl", repo / "new.py"
    f.write_text("x = 1\n")
    h = receipts.blob(repo, "new.py")
    assert receipts.missing(repo, {"new.py": h}, log=log) == {"new.py": ["review", "untangle", "last-review"]}
    monkeypatch.chdir(repo)
    for step, path in zip(receipts.STEPS, ("./new.py", str(f), "new.py")):    # however it is written
        receipts.record(step, repo, [path], log=log)
    assert receipts.missing(repo, {"new.py": h, "gone.py": None}, log=log) == {}
    f.write_text("x = 2\n")                                       # edited after the last review
    h2 = receipts.blob(repo, "new.py")
    assert receipts.missing(repo, {"new.py": h2}, log=log) == {"new.py": ["last-review"]}
    receipts.record("last-review", repo, ["new.py"], log=log, skip="owner: no last review this time")
    assert receipts.missing(repo, {"new.py": h2}, log=log) == {}
    later = datetime.now() + timedelta(days=receipts.WINDOW_DAYS + 1)
    assert receipts.missing(repo, {"new.py": h}, log=log, now=later)["new.py"] == ["review", "untangle", "last-review"]
    for loop_cfg, gaps in (({"preset": "no-triage"}, ["review", "untangle", "last-review"]),
                           ({"review": "self", "untangle": False}, ["review", "last-review"]),
                           ({"review": "off", "untangle": False, "last_review": False}, None),
                           ({"review": "sometimes"}, ["review", "untangle", "last-review"])):  # invalid: the full loop
        monkeypatch.setitem(receipts.stackconfig.CFG, "loop", loop_cfg)
        assert receipts.missing(repo, {"new.py": h}, log=log, now=later).get("new.py") == gaps


# ---- 8 memory lint ----
def test_memlint_finds_drift_and_fixes_copies(tmp_path):
    shared, acct = tmp_path / "shared", tmp_path / "MEMORY.md"
    shared.mkdir()
    line = r"- [Code lints](C:\x\.claude-shared-memory\code-lints.md) — lints (L1-L{})"
    (shared / "INDEX.md").write_text(line.format(2) + "\n", encoding="utf-8")
    acct.write_text("# mine\n" + line.format(1) + "\n", encoding="utf-8")
    (shared / "code-lints.md").write_text("- **L1 a**\n- **L2 b**\n", encoding="utf-8")
    (shared / "architecture-lints.md").write_text("", encoding="utf-8")
    assert len(memlint.copies(shared / "INDEX.md", [acct])) == 1
    assert memlint.ranges(shared, [acct]) == [f"{acct}: L1-L1, last is L2"]
    assert memlint.fix_copies(shared / "INDEX.md", [acct]) == 1
    assert memlint.copies(shared / "INDEX.md", [acct]) == [] and memlint.ranges(shared, [acct]) == []
    assert acct.read_text(encoding="utf-8").startswith("# mine\n")
    rule = " ".join(f"w{i}" for i in range(memlint.SHINGLE + 2))
    (shared / "a.md").write_text("---\nname: a\n---\n" + rule, encoding="utf-8")
    (shared / "b.md").write_text("other words then " + rule, encoding="utf-8")
    (shared / "c.md").write_text("nothing shared here", encoding="utf-8")
    found = memlint.duplicates([shared / "a.md", shared / "b.md", shared / "c.md"])
    assert found == ["a.md and b.md share 3 runs of 14 words"]


REPOS = ["d:/work/proj/repo-a", "d:/work/repob"]


@pytest.mark.parametrize("cmd,cwd,blocked", [
    ("python - <<'EOF'\np = 'C:\\\\Users'\nEOF", "C:/", "L15"),                         # `\\` arrives halved
    ("cat >> notes.md <<'EOF'\nsplit('\\\\')\nEOF", "C:/", "L15"),
    ("cd x && python - <<EOF\nprint('\\$HOME')\nEOF", "C:/", "L15"),                  # unquoted: bash's own escapes
    ("sed -i 's/a/b/' f <<X\nab \\\ncd\nX", "C:/", "L15"),
    ("python - <<'EOF'\np = r'C:\\Users\\x'\nprint('a\\nb', '\\$')\nEOF", "C:/", None),  # lone backslashes arrive intact
    ("cd x && python - <<EOF\nprint('a\\nb')\nEOF", "C:/", None),
    ("python - <<'EOF'\nprint(\"it's\")\nEOF", "C:/", None),
    ("cat > fix_patch.py <<'EOF'\np = 'C:\\x'\nEOF", "C:/", None),
    ("python script.py 'C:\\Users'", "C:/", None),
    ("git commit -m x", "D:/Work/proj/repo-a/gates", "queue"),
    ("cd D:/Work/RepoB && git push", "C:/", "queue"),
    ("git -C 'D:/Work/proj/repo-a' commit -q -m x", "C:/", "queue"),
    ("git -C D:/Work/other commit -m x", "D:/Work/proj/repo-a", None),  # another repo
    ("git commit -m x", "D:/Work/unqueued", None),
    ("git status && git log --oneline -3", "D:/Work/RepoB", None),
    ("git diff HEAD~1 -- commit.py", "D:/Work/RepoB", None),
    ("Set-Location D:/Work/RepoB; git commit -m x", "C:/", "queue"),                # PowerShell tool
    ("Set-Location -Path 'D:/Work/RepoB'; git commit -m x", "C:/", "queue"),
    ("git push origin main", "D:/Work/unqueued", "queue"),                           # any repo: pushes are paused
    ("git -C D:/Work/x remote add origin u", "C:/", "queue"),
    ("gh repo create x --private", "C:/", "queue"),
    ("git remote -v; git log --oneline -1", "D:/Work/unqueued", None),
    ("git commit --no-verify -m x", "D:/Work/unqueued", "queue"),                     # skips gitguard
    ("git -c core.hooksPath=/dev/null commit -m x", "D:/Work/unqueued", "queue"),
    ("git config --get core.hookspath", "D:/Work/unqueued", None),                    # a read is fine
    ("git config core.hooksPath .nohooks", "D:/Work/unqueued", "queue"),
    ("cd repo-a && git commit -m x", "D:/Work/proj", "queue"),                        # relative paths
    ("cd tests && git commit -m x", "D:/Work/RepoB", "queue"),
    ("cd .. && git -C repo-a commit -m x", "D:/Work/proj/other", "queue"),
    ("cd ../other && git commit -m x", "D:/Work/proj/repo-a", None),
    ("cd $ELSEWHERE && git commit -m x", "D:/Work/RepoB", None),                      # unknown: gitguard decides
    ("git --no-pager -c user.name='a b' commit -m x", "D:/Work/RepoB", "queue"),
    ("git -C commit status", "D:/Work/RepoB", None),
    ("git -C 'D:/Work/my repo' push", "C:/", "queue"),
    ("git --no-pager remote add origin u", "C:/", "queue"),
    ("git commit -n -m x", "D:/Work/unqueued", "queue"),                              # short for --no-verify
    ("git commit -m 'a; b' -an", "D:/Work/unqueued", "queue"),
    ("git commit -m 'use head -n 3' | head -n 3", "D:/Work/unqueued", None),
    ("git commit -m x\nhead -n 3 f; git log -n 3", "D:/Work/unqueued", None),
    ("git commit -m 'fix: catch git commit -n'", "D:/Work/unqueued", None),
    ('git commit -m "use \\"head -n 3\\" here"', "D:/Work/unqueued", None),
    ('git commit -m "10\\" screen" -n', "D:/Work/unqueued", "queue"),
    ('git -c a="b\\"c" commit -m x', "D:/Work/RepoB", "queue"),
    ("git -C'D:/Work/RepoB' commit -m x", "C:/", "queue"),
])
def test_bash_guard(cmd, cwd, blocked, monkeypatch):
    monkeypatch.setitem(hooks.CFG, "block_hand_pushes", True)
    out = hooks.bash_guard({"tool_input": {"command": cmd}, "cwd": cwd}, repos=REPOS)
    if blocked is None:
        assert out is None
    else:
        reason = out["hookSpecificOutput"]["permissionDecisionReason"]
        assert out["hookSpecificOutput"]["permissionDecision"] == "deny" and (
            "L15" in reason if blocked == "L15" else "commitq.py" in reason)


def test_scheduled_repos_read_from_the_queue(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "plan.json").write_text(json.dumps({"repo": "D:\\Work\\RepoB\\"}), encoding="utf-8")
    (tmp_path / "plan.json").write_text("not json", encoding="utf-8")
    assert hooks.scheduled_repos(tmp_path) == ["d:/work/repob"]


def test_memory_check_only_for_memory_paths(monkeypatch):
    monkeypatch.setattr(memlint, "lint", lambda: ["x differs"])
    assert hooks.memory_check({"tool_input": {"file_path": "D:\\Work\\repo\\a.py"}}) is None
    out = hooks.memory_check({"tool_input": {"file_path": f"C:\\Users\\me\\{hooks.MEMORY_DIRS[0]}\\code-lints.md"}})
    assert "x differs" in out["hookSpecificOutput"]["additionalContext"]
    monkeypatch.setattr(memlint, "lint", lambda: [])
    assert hooks.memory_check({"tool_input": {"file_path": "C:/Users/me/.claude/projects/p/memory/a.md"}}) is None


def test_lint_table_is_derived_from_the_entries(tmp_path):
    (tmp_path / "code-lints.md").write_text(
        "## Group\n- **L2 Two.** Text.\n  More. Enforced by ruff `X1`. (origin)\n- **L1 One.** Text.\n\n"
        "- **L1 Again.** Enforced by: manual (review).\n", encoding="utf-8")
    (tmp_path / "architecture-lints.md").write_text("- **A1 Arch.** Text.\n", encoding="utf-8")
    (tmp_path / "code-lints-io.md").write_text("- **L3 Three.** Text.\n", encoding="utf-8")   # a topic file
    c, t3, a = "code-lints.md", "code-lints-io.md", "architecture-lints.md"
    assert [e[:4] for e in memlint.lint_entries(tmp_path)] == [("L3", "Three", "manual", t3), ("L2", "Two", "ruff `X1`", c),
                                              ("L1", "One", "manual", c), ("L1", "Again", "manual (review)", c),
                                              ("A1", "Arch", "manual", a)]
    (tmp_path / "INDEX.md").write_text("- lints (L1-L3, A1-A1)\n", encoding="utf-8")
    assert memlint.ranges(tmp_path, [tmp_path / "INDEX.md"]) == []       # the last L id is read from the topic files too
    assert memlint.repeated_ids(tmp_path) == ["lint id L1 is used 2 times"]
    table = memlint.lint_table(tmp_path).splitlines()
    assert table[0].startswith("1 of 5 lints") and table[4].startswith("| L1 |") and table[-1].startswith("| A1 |")


# ---- skill stack ----
def test_skillcheck_finds_copies_bad_frontmatter_and_unknown_router_names(tmp_path):
    import skillcheck
    shared, harness = tmp_path / "shared", tmp_path / "h"
    for part, n, fm in (("core", "devloop", "name: devloop\ndescription: d"),
                        ("modules", "jobs", "name: wrong\ndescription: d")):
        (shared / part / n).mkdir(parents=True)
        (shared / part / n / "SKILL.md").write_text(f"---\n{fm}\n---\n", encoding="utf-8")
    (shared / "LOCAL.md").write_text("x", encoding="utf-8")
    (shared / "core" / "devloop" / "SKILL.md").write_text(
        "---\nname: devloop\ndescription: d\n---\n| 1 | step | `jobs` |\n| 2 | step | `ghost` |\n", encoding="utf-8")
    (harness / "devloop").mkdir(parents=True)                     # a copy, not a link; jobs missing
    found = skillcheck.check(shared, [harness], ["jobs"])
    assert "jobs: frontmatter name is 'wrong'" in found
    assert f"{harness}: no link to jobs" in found
    assert any("separate copy" in f and "devloop" in f for f in found)
    assert "devloop names skill 'ghost', which does not exist" in found
    assert not any("'jobs'" in f and "names skill" in f for f in found)


# ---- installer ----
def _stack(tmp_path):
    root = tmp_path / "skills"
    for part, n in (("core", "devloop"), ("core", "gate"), ("modules", "jobs")):
        (root / part / n).mkdir(parents=True)
        steps = "| 1 | plan | `gate` |\n| - | jobs | `jobs` |\n" if n == "devloop" else ""
        (root / part / n / "SKILL.md").write_text(f"---\nname: {n}\ndescription: d\n---\n{steps}", encoding="utf-8")
    (root / "LOCAL.md").write_text("x", encoding="utf-8")
    acct = tmp_path / "acct"
    (acct / "skills").mkdir(parents=True)
    (acct / "settings.json").write_text(json.dumps({"hooks": {"PreToolUse": [
        {"matcher": "Bash", "hooks": [{"type": "command", "command": "python x/hooks.py bash-guard"}]}]},
        "other": 1}), encoding="utf-8")
    cfg = dict(skills_dir=str(root), harness_skill_dirs=[str(acct / "skills")], account_dirs=[str(acct)],
               modules=["jobs"])
    return root, acct, cfg


def test_install_links_skills_replaces_copies_and_rolls_back(tmp_path, monkeypatch):
    import install
    import skillcheck
    root, acct, cfg = _stack(tmp_path)
    (acct / "skills" / "gate").mkdir()                                   # an old real copy in the way
    (acct / "skills" / "gate" / "SKILL.md").write_text("old", encoding="utf-8")
    steps = install.skill_plan(cfg, cfg["modules"]) + install.hook_plan(cfg)
    assert sorted(s["do"] for s in steps) == ["link", "link", "replace-copy", "write"]
    done = install.apply(steps, tmp_path / "bk")
    assert skillcheck.check(root, cfg["harness_skill_dirs"], cfg["modules"]) == []
    assert (acct / "skills" / "jobs" / "SKILL.md").read_text(encoding="utf-8").startswith("---")
    hooks = json.loads((acct / "settings.json").read_text(encoding="utf-8"))
    assert hooks["other"] == 1 and hooks["hooks"]["PreToolUse"][0]["matcher"] == "Bash|PowerShell"
    assert len(hooks["hooks"]["PreToolUse"]) == 1 and set(hooks["hooks"]) == {h[0] for h in install.HOOKS}
    assert install.skill_plan(cfg, cfg["modules"]) + install.hook_plan(cfg) == []      # second run: nothing
    rec = tmp_path / "rec.json"
    rec.write_text(json.dumps({"steps": done}), encoding="utf-8")
    install.rollback(rec)
    assert (acct / "skills" / "gate" / "SKILL.md").read_text(encoding="utf-8") == "old"
    assert not os.path.lexists(acct / "skills" / "jobs")
    assert json.loads((acct / "settings.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"][0]["matcher"] == "Bash"
    assert (root / "core" / "gate" / "SKILL.md").exists()               # rollback never touches the sources


def test_install_hooks_use_its_own_python_and_dropping_a_module_unlinks_it(tmp_path):
    import install
    root, acct, cfg = _stack(tmp_path)
    install.apply(install.skill_plan(cfg, cfg["modules"]) + install.hook_plan(cfg), tmp_path / "bk")
    command = json.loads((acct / "settings.json").read_text(encoding="utf-8"))["hooks"]["Stop"][0]["hooks"][0]["command"]
    assert command.replace('"', '').startswith(install.PY + " ")
    assert install.PY in install.git_hook_text(tmp_path, "pre-commit")
    install.make_link(acct / "skills" / "my-jobs", root / "modules" / "jobs")      # the owner's own alias stays
    [step] = install.skill_plan(cfg, [])
    assert (step["do"], Path(step["path"]).name) == ("unlink", "jobs")
    install.apply([step], tmp_path / "bk")
    assert not os.path.lexists(acct / "skills" / "jobs") and (root / "modules" / "jobs" / "SKILL.md").exists()
    assert (acct / "skills" / "my-jobs" / "SKILL.md").exists()


def test_plugin_manifests_match_the_tree_and_carry_every_install_hook():
    import install
    import pack
    assert pack.main(["--check"]) == 0
    core = next(p for p in pack.manifests()[".claude-plugin/marketplace.json"]["plugins"] if p["name"] == "devloop")
    commands = [h["command"] for es in core["hooks"].values() for e in es for h in e["hooks"]]
    assert all(any(c.endswith(f"hook.sh\" {name}") for c in commands) for _, _, name, _ in install.HOOKS)


@pytest.mark.skipif(shutil.which("sh") is None, reason="the plugin hooks need sh (Git Bash on Windows)")
def test_plugin_rules_hook_runs_from_a_bare_tree_through_the_launcher(tmp_path):
    root = tmp_path / "stack"
    (root / "core").mkdir(parents=True)
    (root / "modules" / "jobs").mkdir(parents=True)
    for f in ("hook.sh", "hooks.py", "stackconfig.py", "gitguard.py", "stalelock.py"):
        (root / "tools").mkdir(exist_ok=True)
        (root / "tools" / f).write_bytes((Path(__file__).parent / f).read_bytes())
    (root / "ALWAYS.md").write_text("run {tools_dir}/loop.py from {skills_dir}", encoding="utf-8")
    (root / "modules" / "jobs" / "ALWAYS.md").write_text("take a slot", encoding="utf-8")
    env = {**os.environ, "DEVSTACK_CONFIG": str(tmp_path / "none.json"), "CLAUDE_PLUGIN_ROOT": str(root)}

    def rules(*part):
        out = subprocess.run(["sh", str(root / "tools" / "hook.sh"), "rules", *part], input="{}", env=env,
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)["hookSpecificOutput"]["additionalContext"]
    core = rules()
    assert core.startswith(f"run {(root / 'tools').as_posix()}/loop.py from {root.as_posix()}") and "No LOCAL.md" in core
    assert rules("modules/jobs").startswith("take a slot") and "stay off until `modules`" in rules("modules/jobs")
    (root / "extensions" / "orchestration-ext").mkdir(parents=True)
    assert rules("extensions/orchestration-ext").startswith("The orchestration-ext plugin is on")


def test_skillcheck_in_a_plugin_hook_wants_no_skill_links(tmp_path, monkeypatch):
    import skillcheck
    (tmp_path / "core" / "devloop").mkdir(parents=True)
    (tmp_path / "core" / "devloop" / "SKILL.md").write_text("---\nname: devloop\ndescription: d\n---\n", encoding="utf-8")
    (tmp_path / "LOCAL.md").write_text("x", encoding="utf-8")
    monkeypatch.setitem(skillcheck.CFG, "harness_skill_dirs", [str(tmp_path)])
    assert skillcheck.check(tmp_path, modules=[]) == [f"{tmp_path}: no link to devloop"]
    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(tmp_path))
    assert skillcheck.check(tmp_path, modules=[]) == []


def test_install_modules_none_drops_every_module_from_the_cli(tmp_path, monkeypatch, capsys):
    import install
    root, acct, cfg = _stack(tmp_path)
    install.apply(install.skill_plan(cfg, cfg["modules"]), tmp_path / "bk")
    conf = tmp_path / "devstack.json"
    conf.write_text(json.dumps(dict(cfg, commit_schedule=str(tmp_path / "none"), instruction_files=[])), encoding="utf-8")
    monkeypatch.setenv("DEVSTACK_CONFIG", str(conf))
    assert install.main(["--modules", "none"]) == 0
    assert f"would unlink {acct / 'skills' / 'jobs'}" in capsys.readouterr().out


@pytest.mark.skipif(os.name != "nt", reason="Git Bash paths")
def test_bash_guard_follows_git_bash_drive_paths():
    assert hooks.queued_repo_commit("cd /d && cd Work/RepoB && git commit -m x", "C:/", REPOS)
    assert hooks.queued_repo_commit("cd /d/Work/RepoB && git commit -m x", "C:/", REPOS)
    assert not hooks.queued_repo_commit("cd /d && git commit -m x", "D:/Work/RepoB", REPOS)


def test_a_folder_moved_aside_comes_back_when_its_link_fails(tmp_path, monkeypatch):
    import install
    mine = tmp_path / "acct" / "skills" / "gate"
    mine.mkdir(parents=True)
    (mine / "SKILL.md").write_text("mine", encoding="utf-8")
    monkeypatch.setattr(install, "make_link", lambda p, target: 1 / 0)
    done = []
    with pytest.raises(ZeroDivisionError):
        install.apply([{"do": "replace-copy", "path": str(mine), "target": "x"}], tmp_path / "bk", done)
    record = tmp_path / "rec.json"
    record.write_text(json.dumps({"steps": done}), encoding="utf-8")
    install.rollback(record)
    assert (mine / "SKILL.md").read_text(encoding="utf-8") == "mine"


def test_an_install_that_fails_midway_still_leaves_a_rollback_record(tmp_path, monkeypatch):
    import install
    root, acct, cfg = _stack(tmp_path)
    monkeypatch.setattr(install, "STATE", tmp_path / "state")
    conf = tmp_path / "devstack.json"
    conf.write_text(json.dumps(dict(cfg, commit_schedule=str(tmp_path / "none"), instruction_files=[])), encoding="utf-8")
    monkeypatch.setenv("DEVSTACK_CONFIG", str(conf))
    steps = [{"do": "mkdir", "path": str(tmp_path / "made")}, {"do": "mkdir", "path": str(tmp_path / "no" / "parent")}]
    monkeypatch.setattr(install, "setup_steps", lambda *a: steps)
    with pytest.raises(FileNotFoundError):
        install.main(["--apply"])
    [record] = (tmp_path / "state").glob("install-*.json")
    install.rollback(record)
    assert not (tmp_path / "made").exists()


def test_skillcheck_flags_unknown_module_and_missing_local(tmp_path):
    import skillcheck
    root, acct, cfg = _stack(tmp_path)
    (root / "LOCAL.md").unlink()
    found = skillcheck.check(root, [], ["nope"])
    assert any("module 'nope'" in f for f in found) and any("LOCAL.md" in f for f in found)


def test_skillcheck_flags_a_skill_devloop_never_names(tmp_path):
    import skillcheck
    root, _acct, _cfg = _stack(tmp_path)
    (root / "core" / "orphan").mkdir()
    (root / "core" / "orphan" / "SKILL.md").write_text("---\nname: orphan\ndescription: d\n---\n", encoding="utf-8")
    assert skillcheck.check(root, [], []) == ["orphan: devloop never names it, so no loop step runs it"]


# ---- task claims ----
def test_claims_keep_other_agents_off_until_they_expire(tmp_path):
    import taskgraph as tg
    p = tmp_path / "tasks.json"
    p.write_text(json.dumps({"tasks": {"a": {"deps": []}, "b": {"deps": ["a"]}}}), encoding="utf-8")
    t0 = datetime(2026, 11, 28, 12, 0).astimezone()
    tg.claim(p, "a", "opus", 1, at=t0)
    assert tg.load(p)["a"]["status"] == "running" and tg.ready(tg.load(p)) == []
    with pytest.raises(SystemExit, match="claimed by opus"):
        tg.claim(p, "a", "rev", at=t0 + timedelta(minutes=30))
    with pytest.raises(SystemExit, match="claimed by opus"):
        tg.finish(p, "a", "done", "rev", at=t0 + timedelta(minutes=30))
    tg.claim(p, "a", "opus", 2, renew=True, at=t0 + timedelta(minutes=50))           # renew keeps the start
    assert tg.load(p)["a"]["claim"]["at"] == t0.isoformat(timespec="seconds")
    later = t0 + timedelta(hours=3)
    assert tg.claim_state(tg.load(p)["a"], later)[0] == "expired"
    c = tg.claim(p, "a", "rev", at=later)                                            # expired: may take over
    assert c["took_over_from"] == "opus"
    tg.finish(p, "a", "done", "rev", at=later)
    assert "claim" not in tg.load(p)["a"] and tg.ready(tg.load(p)) == ["b"]
    assert not lock_held(tmp_path / "tasks.json.lock") and not (tmp_path / "tasks.json.tmp").exists()


def test_claim_refuses_done_and_a_dead_holders_lock_file_does_not_block(tmp_path):
    import taskgraph as tg
    p = tmp_path / "tasks.json"
    p.write_text(json.dumps({"tasks": {"a": {"deps": [], "status": "done"}}}), encoding="utf-8")
    (tmp_path / "tasks.json.lock").write_text("")                                     # left by a holder that exited
    with pytest.raises(SystemExit, match="is done"):
        tg.claim(p, "a", "opus")


# ---- ambitions ----
def test_ambitions_link_to_goals_by_id_and_derive_their_state(tmp_path):
    import taskgraph as tg
    p = tmp_path / "tasks.json"
    p.write_text(json.dumps({"tasks": {"g1": {"deps": []}, "g2": {"deps": ["g1"]}}, "note": "kept"}),
                 encoding="utf-8")
    tg.edit_doc(p, ambitions.set_ambition, "a1", "medium", "open benchmark")
    tg.edit_doc(p, ambitions.set_ambition, "a2", "low", "paper")
    assert ambitions.view(tg.load_doc(p))["a1"]["state"] == "needs-hash-out"
    tg.edit_doc(p, ambitions.serve, "g1", "a1")
    tg.edit_doc(p, ambitions.serve, "g2", "a1")
    tg.edit_doc(p, ambitions.serve, "g2", "a1")                                                       # idempotent
    view = ambitions.view(tg.load_doc(p))
    assert view["a1"] == {"what": "open benchmark", "confidence": "medium", "state": "in-progress",
                            "goals": ["g1", "g2"], "done": 0, "total": 2}
    tg.finish(p, "g1", "done")
    tg.finish(p, "g2", "done")
    assert ambitions.view(tg.load_doc(p))["a1"]["state"] == "goals-done"
    tg.edit_doc(p, ambitions.retire, "a2", "owner: out of scope")
    assert ambitions.view(tg.load_doc(p))["a2"]["state"] == "retired"
    doc = tg.load_doc(p)
    assert doc["note"] == "kept" and doc["tasks"]["g2"]["serves"] == ["a1"]       # other keys survive saves
    with pytest.raises(SystemExit, match="no ambition"):
        tg.edit_doc(p, ambitions.serve, "g1", "a9")
    doc["tasks"]["g1"]["serves"].append("ghost")
    assert tg.problems(doc, "x/tasks.json") == ["g1: serves unknown ambition ghost"]

AGENT = {"CLAUDECODE": "1"}


def guard_fixture(tmp_path):
    sched = tmp_path / "sched"
    (sched / "paced").mkdir(parents=True)
    (sched / "plan.json").write_text(json.dumps({"repo": "D:/Work/RepoB", "push": [["main", "main"]]}), encoding="utf-8")
    branches = tmp_path / "branches.json"
    branches.write_text(json.dumps([{"repo": "D:/Work/paced", "local": "master", "remote": "main"}]), encoding="utf-8")
    return sched, branches


@pytest.mark.parametrize("env,idx,ok", [
    ({}, None, True),                         # a person's own terminal: never blocked
    (AGENT, None, False),                     # agent hand commit
    (AGENT, "snapshot.index", True),          # the queue's own commit
    (AGENT, "paced/snapshot.index", True),     # a folder pacer's index
    (AGENT, "other.index", False),
])
def test_gitguard_pre_commit(tmp_path, env, idx, ok):
    sched, _ = guard_fixture(tmp_path)
    env = {**env, **({"GIT_INDEX_FILE": str(sched / idx)} if idx else {})}
    assert gitguard.decide("pre-commit", env, "D:/Work/RepoB", sched)[0] is ok


@pytest.mark.parametrize("repo,ref,ok", [
    ("D:/Work/RepoB", "refs/heads/main x refs/heads/main y", True),       # in plan.json "push"
    ("D:/Work/RepoB", "refs/heads/dev x refs/heads/dev y", False),
    ("d:\\work\\paced\\","refs/heads/master x refs/heads/main y", True),   # in branches.json
    ("D:/Work/paced", "refs/heads/master x refs/heads/master y", False),
    ("D:/Work/unqueued", "refs/heads/main x refs/heads/main y", False),
    ("D:/Work/paced", "abc123 onbranch refs/heads/main y", True),           # push_schedule's sha:refs/heads/main
    ("D:/Work/paced", "abc123 elsewhere refs/heads/main y", False),         # a sha not on master
    ("D:/Work/paced", "abc123 onbranch refs/heads/other y", False),
])
def test_gitguard_pre_push(tmp_path, repo, ref, ok):
    sched, branches = guard_fixture(tmp_path)
    on_master = lambda _repo, sha, branch: sha == "onbranch" and branch == "master"  # noqa: E731
    assert gitguard.decide("pre-push", AGENT, repo, sched, [ref], branches=branches, ancestor=on_master)[0] is ok


def test_gitguard_markers_case_and_prefix():
    assert gitguard.agent_marker({"T3CODE_THREAD_ID": "x", "PATH": "y"}, ["t3code_"]) == "T3CODE_THREAD_ID"
    assert gitguard.agent_marker({"PATH": "y"}, ["CLAUDECODE"]) is None


def test_a_new_task_needs_a_name_and_a_line_that_say_what_it_is(tmp_path, monkeypatch):
    monkeypatch.setitem(stackconfig.CFG, "settings", {"task_names": True})
    import taskgraph as tg
    p = tmp_path / "tasks.json"
    for tid in ("t1", "d2-gate", "x7f3-qzkt-bbvw", "new-task", "m-3d", "fix", "a-very-long-name-that-goes-on-for-much-too-long"):
        with pytest.raises(SystemExit, match="real words"):
            tg.add(p, tid, "measure how fast it is")
    for what in ("do it", "word " * 31):
        with pytest.raises(SystemExit, match="4 to 30 words"):
            tg.add(p, "a60-more-designs", what)
    tg.add(p, "a60-more-designs", "run the check on five more designs")
    tg.edit_doc(p, lambda doc: doc["tasks"].update({"d3-gate": {"what": "added to the file by hand"}}))
    assert ["d3-gate" in x for x in tg.problems(tg.load_doc(p), p)] == [True]
    with pytest.raises(SystemExit, match="real words"):
        tg.claim(p, "d3-gate", "a")


def test_tasks_named_before_the_rule_keep_working(tmp_path, monkeypatch):
    monkeypatch.setitem(stackconfig.CFG, "settings", {"task_names": True})
    import taskgraph as tg
    p = tmp_path / "tasks.json"
    p.write_text(json.dumps({"tasks": {"d1": {"what": "old"}, "d2": {}}}), encoding="utf-8")
    assert tg.problems(tg.load_doc(p), p) == []
    tg.claim(p, "d1", "a")
    tg.finish(p, "d1", "todo", "a")
    tg.claim(p, "d2", "a")
    assert tg.load_doc(p)["old_names"] == ["d1", "d2"] and tg.problems(tg.load_doc(p), p) == []


GOAL = "Goal: the page loads fast. Done when: it opens in under 1 s on the phone. Limits: no new packages, 2 days."


def test_a_goal_waits_for_the_owners_yes_and_ends_with_a_check(tmp_path):
    import taskgraph as tg
    p = tmp_path / "tasks.json"
    with pytest.raises(SystemExit, match="done when"):
        tg.set_goal(p, "Goal: the page loads fast. Limits: 2 days")
    assert not p.exists() and tg.set_goal(p, GOAL) == "a1"
    g = tg.load_doc(p)["ambitions"]["a1"]
    assert (g["what"], g["done_when"], g["limits"]) == ("the page loads fast", "it opens in under 1 s on the phone",
                                                        "no new packages, 2 days")
    with pytest.raises(SystemExit, match="no plan yet"):
        tg.approve(p, "a1", "yes")
    for t in ("measure-load-time", "split-long-pages", "extra-page-cache"):
        tg.add(p, t, "one step of the plan")
        tg.edit_doc(p, ambitions.serve, t, "a1")
    assert tg.ready(tg.load(p)) == ["a1-ok"] and tg.for_owner(tg.load(p)["a1-ok"])
    for start in (lambda: tg.claim(p, "split-long-pages", "a"), lambda: tg.set_status(p, "split-long-pages", "running"),
                  lambda: tg.finish(p, "split-long-pages", "done"),
                  lambda: tg.claim(p, "a1-check", "a")):
        with pytest.raises(SystemExit, match="waits on a1-ok"):
            start()
    with pytest.raises(SystemExit, match="owner's words"):
        tg.finish(p, "a1-ok", "done")
    tg.approve(p, "a1", "yes, go")
    assert tg.load(p)["a1-ok"]["note"] == "yes, go" and tg.ready(tg.load(p)) == ["measure-load-time", "split-long-pages", "extra-page-cache"]
    tg.finish(p, "measure-load-time", "done")
    tg.finish(p, "extra-page-cache", "dropped")
    with pytest.raises(SystemExit, match="waits on split-long-pages"):
        tg.claim(p, "a1-check", "a")
    tg.finish(p, "split-long-pages", "done")
    token = tg.claim(p, "a1-check", "a")["attempt"]
    tg.add(p, "late-extra-step", "one more step of it")
    with pytest.raises(SystemExit, match="release a1-check first"):
        tg.edit_doc(p, ambitions.serve, "late-extra-step", "a1")
    with pytest.raises(SystemExit, match="what shows it"):
        tg.finish(p, "a1-check", "done", "a")
    tg.main([str(p), "met", "a1", "a", token, "0.8", "s", "on", "the", "phone"])
    assert tg.load(p)["a1-check"]["note"] == "0.8 s on the phone"
    assert ambitions.view(tg.load_doc(p))["a1"]["state"] == "met"
    tg.edit_doc(p, ambitions.set_ambition, "a21", "high", "a plain ambition")
    for t in ("a21-more-checks", "a21-check"):
        tg.edit_doc(p, lambda doc, t=t: doc["tasks"].update({t: {"what": "an ordinary task here", "serves": ["a21"]}}))
    tg.finish(p, "a21-check", "done")
    assert ambitions.view(tg.load_doc(p))["a21"]["state"] == "in-progress"


def test_an_ambition_takes_in_the_goals_under_it(tmp_path):
    import taskgraph as tg
    p = tmp_path / "tasks.json"
    tg.set_goal(p, "Goal: g. Done when: d.")
    with pytest.raises(SystemExit, match="not a live ambition"):
        tg.set_goal(p, "Goal: h. Done when: d. Under: a2")
    tg.edit_doc(p, ambitions.set_ambition, "a2", "high", "long term")
    state = lambda a: ambitions.view(tg.load_doc(p))[a]["state"]  # noqa: E731
    assert state("a2") == "needs-hash-out"
    assert tg.set_goal(p, "Goal: opens in under 2 s. Done when: d. Under: a2.") == "a3"
    tg.edit_doc(p, ambitions.serve, "a1", "a2")
    with pytest.raises(SystemExit, match="under another goal"):
        tg.edit_doc(p, ambitions.serve, "a1", "a3")
    assert (state("a2"), state("a3")) == ("in-progress", "needs-hash-out")
    for t, g in (("load-rows-lazily", "a1"), ("index-search-words", "a3")):
        tg.add(p, t, "one step of the plan")
        tg.edit_doc(p, ambitions.serve, t, g)
    assert state("a1") == "needs-approval" and ambitions.view(tg.load_doc(p))["a2"]["total"] == 6
    for t, g in (("load-rows-lazily", "a1"), ("index-search-words", "a3")):
        tg.approve(p, g, "yes")
        assert state(g) == "in-progress"
        tg.finish(p, t, "done")
        tg.finish(p, f"{g}-check", "done", "a", attempt=tg.claim(p, f"{g}-check", "a")["attempt"], note="seen")
        assert state(g) == "met" and state("a2") == {"a1": "in-progress", "a3": "goals-done"}[g]


def test_a_goal_can_leave_out_limits_and_retiring_it_drops_its_open_tasks(tmp_path):
    import taskgraph as tg
    p = tmp_path / "tasks.json"
    tg.set_goal(p, GOAL)
    assert tg.set_goal(p, "Faster tests\nDONE WHEN: the suite takes 60 s") == "a2"
    assert tg.load_doc(p)["ambitions"]["a2"]["limits"] == "none given"
    tg.edit_doc(p, ambitions.set_ambition, "a3", "high", "long term")
    for t in ("own-goal-step", "both-aims-step"):
        tg.add(p, t, "one step of the plan")
        tg.edit_doc(p, ambitions.serve, t, "a2")
    tg.edit_doc(p, ambitions.serve, "both-aims-step", "a3")
    assert ambitions.goals_check(tg.load(p), "## Own [task: own-goal-step]\n## Both [task: both-aims-step]\n") == []
    tg.edit_doc(p, ambitions.retire, "a2", "not needed")
    assert {t: v["status"] for t, v in tg.load(p).items()} == {"own-goal-step": "dropped", "both-aims-step": "todo", "a2-ok": "dropped",
                                                              "a2-check": "dropped"}


def test_a_goal_starts_a_task_list_here_that_git_does_not_see(tmp_path, monkeypatch, capsys):
    import devloop
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    monkeypatch.chdir(repo)
    monkeypatch.setitem(taskgraph.CFG, "tasks", str(tmp_path / "elsewhere" / "tasks.json"))
    devloop.main(["goal", GOAL])
    assert "a1" in taskgraph.load_doc(repo / "tasks.json")["ambitions"] and "approve a1" in capsys.readouterr().out
    assert subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True, check=True).stdout == ""


def test_goals_check_pairs_headings_with_tasks():
    tasks = {"a": {"status": "todo"}, "b": {"status": "done"}, "c": {"status": "running"}, "d": {}, "e": {}}
    text = ("# Goals\n\n## 1. Do A [task: a]\nprose\n## 2. Old B [task: b]\n## 3. Free text\n## 4. Gone [task: z]\n"
            "## 5. E [task: e]\n")
    assert ambitions.goals_check(tasks, text) == [
        "goals.md: heading for b (done): pop it",
        "goals.md: heading for z (not in tasks.json): pop it",
        "goals.md: no heading for live task c",
        "goals.md: no heading for live task d",
        "goals.md: 1 headings carry no [task: id] tag",
    ]


def test_lint_ids_retire_and_prune(tmp_path):
    (tmp_path / "code-lints-io.md").write_text(
        "## Io\n- **L1 Text files name their encoding.** Body. Enforced by ruff `PLW1514`.\n"
        "- **L2 Shell heredocs break on escaping.** Body; hooks.py denies it.\n"
        "- **L3 Heredocs in shells break escaping.** Body.\n- **L4 Old rule.** Body.\n", encoding="utf-8")
    (tmp_path / "architecture-lints.md").write_text("- **A1 Arch.** Text.\n", encoding="utf-8")
    log = tmp_path / "context.md"
    log.write_text("Lints applied: L1, L2, A1.\n", encoding="utf-8")
    recs = [{"kind": "hit", "lint": "L9"}]
    found = memlint.prune(tmp_path, logs=[log], recs=recs)
    assert "merge?: L2 and L3 have near-identical titles" in found
    assert any(f.startswith("tag: L2 ") for f in found)                       # names hooks.py, no Enforced by
    assert [f.split(" (")[0] for f in found if f.startswith("idle")] == [
        "idle: L3 Heredocs in shells break escaping", "idle: L4 Old rule"]   # L1 is enforced, L2/A1 cited
    assert memlint.retire("L4", "merged into L1", tmp_path).startswith("L4 moved")
    assert "L4" not in (tmp_path / "code-lints-io.md").read_text(encoding="utf-8")
    assert "Retired" in (tmp_path / "lints-retired.md").read_text(encoding="utf-8")
    assert memlint.next_id("L", tmp_path) == "L5"                             # the retired id stays taken
    assert memlint.repeated_ids(tmp_path) == []


@pytest.mark.parametrize("body,recs,is_idle", [
    ("Seen 14 Dec 2026.", [], True),
    ("Seen 14 Dec 2026, again 30 Dec 2026.", [], False),                                            # too young
    ("Seen 14 Dec 2026.", [{"kind": "decision", "outcome": "missed", "lint": "L1"}], False),        # a mistake it covers
    ("Seen 14 Dec 2026.", [{"kind": "hit", "lint": "L1"}], False),
    ("No day.", [{"kind": "decision", "outcome": "lint", "lint": "L1", "t": "2026-12-30T10:00:00+08:00"}], False),
])
def test_a_lesson_is_idle_once_old_and_never_used(body, recs, is_idle):
    rows = [("L1", "A rule", "manual", "common.md", body)]
    assert bool(memlint.idle(rows, recs, logs=[], today=date(2027, 1, 1))) is is_idle


def test_every_function_an_extension_declares_exists():
    root = Path(stackconfig.__file__).parents[1]
    for has, tools in ((json.loads(p.read_text(encoding="utf-8")), p.parent / "tools") for p in root.glob("extensions/*/provides.json")):
        for target in [*has["calls"].values(), *(f"{m}:main" for m in has["commands"].values())]:
            module, func = target.split(":")
            assert f"def {func}(" in (tools / f"{module}.py").read_text(encoding="utf-8"), target


def test_an_edit_to_the_installed_copy_is_called_out_but_a_worktree_or_its_notes_are_not(tmp_path, monkeypatch):
    live = tmp_path / "live"
    (live / "tools").mkdir(parents=True)
    for name in ("tools/a.py", "notes.md"):
        (live / name).write_text("x = 1", encoding="utf-8")
    for cmd in (["init", "-q"], ["add", "tools"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "one"],
                ["worktree", "add", "-q", str(tmp_path / "tree")]):
        subprocess.run(["git", "-C", str(live), *cmd], check=True)
    monkeypatch.setitem(hooks.CFG, "skills_dir", str(live))
    said = {p: hooks.live_copy(str(tmp_path / p)) for p in ("live/tools/a.py", "live/notes.md", "tree/tools/a.py")}
    assert said == {"live/tools/a.py": True, "live/notes.md": False, "tree/tools/a.py": False}


@pytest.mark.parametrize("cmd,refused", [
    ('git commit -m "fix: x" -m "Co-Authored-By: Claude <noreply@anthropic.com>"', "no_ai_credit"),
    ("git commit -qm \"$(cat <<'EOF'\nfix: x\n\nGenerated with [Claude Code](u)\nEOF\n)\"", "no_ai_credit"),
    ("gh pr create --title 'Speed' --body 'As planned in goals.md'", "private_workflow"),
    ("git commit -F msg.txt", "no_ai_credit"),
    ("git commit -aF msg.txt", "no_ai_credit"),
    ("cd sub && gh pr create --title t --body-file=../msg.txt", "no_ai_credit"),
    ("git commit -F missing.txt", None),
    ("python taskgraph.py tasks.json done x; git commit -m 'fix: faster page'", None),             # only the message counts
    ("git commit -m 'docs: how to call the Claude API'", None),                                     # a topic, not a credit
    ("echo 'Co-Authored-By: Claude'", None),
])
def test_a_commit_or_pull_request_text_is_held_to_the_house_rules(tmp_path, monkeypatch, cmd, refused):
    (tmp_path / "msg.txt").write_text("fix: x. Written with Claude", encoding="utf-8")
    event = {"tool_input": {"command": cmd}, "cwd": str(tmp_path)}
    assert hooks.bash_guard(event, repos=[]) is None                          # off unless the owner chose them
    monkeypatch.setitem(stackconfig.CFG, "settings", {"no_ai_credit": True, "private_workflow": True})
    out = hooks.bash_guard(event, repos=[])
    assert (refused in out["hookSpecificOutput"]["permissionDecisionReason"]) if refused else out is None


def test_a_character_the_pipe_lacks_does_not_stop_a_command(tmp_path):
    (tmp_path / "tasks.json").write_text(json.dumps({"tasks": {"measure-page-speed": {"what": "Under 1 s \u2192 good", "status": "todo"}}}), encoding="utf-8")
    r = subprocess.run([sys.executable, str(Path(hooks.__file__).with_name("taskgraph.py")), str(tmp_path / "tasks.json"), "next"], capture_output=True, check=False,
                       env={**os.environ, "PYTHONIOENCODING": "cp1252"})
    assert r.returncode == 0 and b"Under 1 s" in r.stdout


def test_the_plan_page_follows_the_task_file_and_spares_a_page_of_somebody_elses(tmp_path):
    import taskgraph as tg
    path, page = tmp_path / "tasks.json", tmp_path / "plan.md"
    path.write_text(json.dumps({"tasks": {}, "ambitions": {}}), encoding="utf-8")
    tg.main([str(path), "ambition", "new", "high", "Make the page fast", "--asked", "faster please"])
    assert not page.exists()                                                  # only for a project that asked
    tg.main([str(path), "page"])
    for tid, what in (("measure-page-speed", "Measure how fast the page loads"), ("pick-target-speed", "Choose the speed the page must reach")):
        tg.main([str(path), "add", tid, what, "--for", "a1"])
    tg.main([str(path), "note", "measure-page-speed", "On a phone too."])
    tg.main([str(path), "ask", "pick-target-speed", "choose", "How fast should the page load?", "--options", "1 s | 2 s", "--pick", "1 s: people leave after that"])
    text = page.read_text(encoding="utf-8")
    assert "- **measure-page-speed** (ready): Measure how fast the page loads\n  On a phone too.\n- **pick-target-speed** (waits on you)" in text
    assert "## Waiting on you\n\n- **pick-target-speed**: How fast should the page load? Recommended: 1 s, because" in text
    tg.main([str(path), "done", "measure-page-speed"])
    assert "measure-page-speed" not in page.read_text(encoding="utf-8") and "1 of 2 tasks done" in page.read_text(encoding="utf-8")
    page.write_text("my own plan", encoding="utf-8")
    tg.main([str(path), "drop", "pick-target-speed"])
    assert page.read_text(encoding="utf-8") == "my own plan"
    other = tmp_path / "tasks-plan.md"
    assert not other.exists()
    tg.main([str(path), "page"])
    assert "1 of 1 tasks done" in other.read_text(encoding="utf-8") and page.read_text(encoding="utf-8") == "my own plan"
    page.unlink()
    tg.main([str(path), "add", "write-release-notes", "Write what is new in this release"])
    assert "write-release-notes" in other.read_text(encoding="utf-8") and not page.exists()     # the page in use stays the page
    page.write_text("my own plan", encoding="utf-8")
    other.write_text("mine as well", encoding="utf-8")
    tg.main([str(path), "note", "pick-target-speed", "Dropped."])              # two pages of somebody's own stop no task change
    with pytest.raises(SystemExit, match="move one first"):
        tg.main([str(path), "page"])


def test_hand_pushes_allowed_unless_configured(monkeypatch):
    monkeypatch.setitem(hooks.CFG, "block_hand_pushes", False)
    assert hooks.bash_guard({"tool_input": {"command": "git push origin main"}, "cwd": "D:/Work/unqueued"}, repos=[]) is None
    out = hooks.bash_guard({"tool_input": {"command": "git push"}, "cwd": "D:/Work/RepoB"}, repos=["d:/work/repob"])
    assert "commitq.py" in out["hookSpecificOutput"]["permissionDecisionReason"]   # a queued repo stays guarded


def test_break_stale_keeps_fresh_locks_and_breaks_old_ones(tmp_path):
    lock = tmp_path / "x.lock"
    lock.write_text("", encoding="utf-8")
    assert stalelock.break_stale(lock, 60) is False and lock.exists()         # fresh: a live holder's
    os.utime(lock, (time.time() - 120, time.time() - 120))
    assert stalelock.break_stale(lock, 60) is True and not lock.exists()      # old: broken
    d = tmp_path / "m.mutex"
    d.mkdir()
    os.utime(d, (time.time() - 120, time.time() - 120))
    assert stalelock.break_stale(d, 30) is True and not d.exists()            # a folder mutex too
    assert list(tmp_path.iterdir()) == []                                      # no .stale leftovers


def test_a_malformed_holder_file_is_skipped(tmp_path):
    (tmp_path / "slots").mkdir()
    (tmp_path / "slots" / "bad.json").write_text(json.dumps({"id": "x"}), encoding="utf-8")
    assert slots.holders(tmp_path) == []


def test_instruction_block_with_one_marker_is_refused(tmp_path):
    import install
    (tmp_path / "ALWAYS.md").write_text("rules", encoding="utf-8")
    f = tmp_path / "CLAUDE.md"
    f.write_text("mine\n" + install.BEGIN + "\nold\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="only one of the devstack markers"):
        install.instructions_plan({"instruction_files": [str(f)]}, tmp_path)


def test_instruction_block_adds_rules_only_for_installed_modules(tmp_path):
    import install
    (tmp_path / "ALWAYS.md").write_text("core rules", encoding="utf-8")
    for m in ("jobs", "commit-queue"):
        (tmp_path / "modules" / m).mkdir(parents=True)
        (tmp_path / "modules" / m / "ALWAYS.md").write_text(f"{m} rules", encoding="utf-8")
    f = tmp_path / "CLAUDE.md"
    [step] = install.instructions_plan({"instruction_files": [str(f)]}, tmp_path, ["jobs"])
    text = step["text"]
    assert "core rules" in text and "jobs rules" in text and "commit-queue rules" not in text


def test_optional_rules_reach_only_who_chose_them(tmp_path, monkeypatch):
    import install
    root = Path(__file__).resolve().parent.parent
    f = tmp_path / "CLAUDE.md"

    def block(settings):
        return install.instructions_plan({"instruction_files": [str(f)], "tools_dir": "T", "skills_dir": "S", "settings": settings}, root)[0]["text"]
    plain, chosen = block({}), block({"no_ai_credit": True, "small_code": True})
    assert not [w for w in ("attribution", "ponytail", "machinery", "Docstrings", "Task names") if w in plain]
    assert "**No AI attribution**" in chosen and "ponytail" in chosen and "machinery" not in chosen and "S/LOCAL.md" in chosen
    f.write_text(chosen, encoding="utf-8")
    for k, v in {"instruction_files": [str(f)], "skills_dir": str(root), "settings": {"no_ai_credit": True, "small_code": True},
                 "projects": {tmp_path.as_posix(): {"small_code": False, "short_comments": True}}}.items():
        monkeypatch.setitem(stackconfig.CFG, k, v)
    said = hooks.here_rules(str(tmp_path))
    assert "**Comments**" in said and "off for this project: Code." in said and hooks.here_rules(str(root)) == ""


def test_a_blocked_heredoc_is_saved_and_ready_to_run(tmp_path, monkeypatch):
    monkeypatch.setitem(hooks.CFG, "events_log", str(tmp_path / "events.jsonl"))
    body = "print(len('C:" + "\\" * 2 + "x'))"
    cmd = f"cd . && python - <<'EOF' | cat\n{body}\nEOF\necho after"
    said = hooks.bash_guard({"tool_input": {"command": cmd}}, repos=[])["hookSpecificOutput"]["permissionDecisionReason"]
    ready = said.split("run this instead:\n")[1]
    [saved] = (tmp_path / "scripts").iterdir()
    assert saved.read_text(encoding="utf-8") == body + "\n" and saved.as_posix() in ready and ready.endswith("| cat\necho after")
    if shutil.which("bash") and os.name != "nt":
        assert subprocess.run(["bash", "-c", ready], capture_output=True, text=True, check=True).stdout.split() == ["4", "after"]
    assert hooks.by_file("python - <<EOF\nprint('$HOME" + "\\" * 2 + "')\nEOF") is None      # bash was to fill in $HOME


def test_rollback_also_undoes_config_and_local(tmp_path):
    import install
    root = tmp_path / "skills"
    root.mkdir()
    (root / "LOCAL.example.md").write_text("fill me", encoding="utf-8")
    cfg_file = tmp_path / "devstack.json"
    steps = install.setup_steps([{"do": "config", "path": str(cfg_file), "modules": ["jobs"]},
                                 {"do": "local", "path": str(root / "LOCAL.md")}], {"modules": []}, cfg_file, root)
    done = install.apply(steps, tmp_path / "bk")
    assert json.loads(cfg_file.read_text(encoding="utf-8"))["modules"] == ["jobs"]
    assert (root / "LOCAL.md").read_text(encoding="utf-8") == "fill me"
    rec = tmp_path / "rec.json"
    rec.write_text(json.dumps({"steps": done}), encoding="utf-8")
    (root / "LOCAL.md").write_text("filled in by the owner", encoding="utf-8")
    install.rollback(rec)
    assert not cfg_file.exists() and (root / "LOCAL.md").read_text(encoding="utf-8") == "filled in by the owner"


def test_starter_lints_seed_only_a_memory_folder_without_an_index_and_roll_back(tmp_path):
    import install
    root, memory, mine = tmp_path / "skills", tmp_path / "memory", tmp_path / "mine"
    (root / "lints").mkdir(parents=True)
    mine.mkdir()
    for name in ("INDEX.md", "common.md"):
        (root / "lints" / name).write_text(f"starter {name}", encoding="utf-8")
    (mine / "INDEX.md").write_text("mine", encoding="utf-8")
    assert install.lints_plan({"memory_dir": str(mine)}, root) == []
    steps = install.lints_plan({"memory_dir": str(memory)}, root)
    assert sorted(Path(s["path"]).name for s in steps) == ["INDEX.md", "common.md"]
    rec = tmp_path / "rec.json"
    rec.write_text(json.dumps({"steps": install.apply(steps, tmp_path / "bk")}), encoding="utf-8")
    assert (memory / "lints" / "common.md").read_text(encoding="utf-8") == "starter common.md"
    assert install.lints_plan({"memory_dir": str(memory)}, root) == []
    install.rollback(rec)
    assert not (memory / "INDEX.md").exists() and not (memory / "lints" / "common.md").exists()


# ---- stop and pre-compact hooks ----
@pytest.fixture
def graph(tmp_path, monkeypatch):
    monkeypatch.setattr(hooks, "NUDGES", tmp_path / "nudges.json")
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "events.jsonl")
    monkeypatch.setitem(hooks.CFG, "stop_nudges", 2)
    p = tmp_path / "proj" / "tasks.json"
    p.parent.mkdir()
    p.write_text(json.dumps({"tasks": {"a": {"deps": []}, "b": {"deps": []}, "c": {"deps": [], "owner": "student"},
                                       "d": {"deps": ["a"]}}}), encoding="utf-8")
    taskgraph.claim(p, "a", "opus:abcd1234")
    return p


def test_stop_sends_a_task_session_back_until_it_gives_a_reason_or_hits_the_cap(graph):
    ev = {"session_id": "abcd1234-0000", "cwd": str(graph.parent / "src")}
    out = hooks.stop(ev)
    assert out["decision"] == "block" and "you hold a" in out["reason"] and "free agent tasks: b." in out["reason"]
    assert hooks.stop({**ev, "session_id": "ffff0000-1"}) is None                  # never worked this graph
    assert hooks.stop({**ev, "last_assistant_message": "Done.\nStopping: owner question on the bar"}) is None
    assert eventlog.state(eventlog.LOG)["stop-guard"]["event"] == "stopped"
    assert hooks.stop(ev)["decision"] == "block"                                   # nudge 2 of 2
    assert hooks.stop(ev) is None                                                  # cap reached
    taskgraph.claim(graph, "b", "opus:abcd1234")                                   # progress resets the cap
    assert "1 of 2" in hooks.stop(ev)["reason"]
    hooks.NUDGES.write_text(json.dumps({"abcd1234": 2}), encoding="utf-8")          # an older bare-int counter
    assert hooks.stop(ev)["decision"] == "block"


def test_stop_lets_a_session_wait_on_a_background_task_and_says_how(graph):
    ev = {"session_id": "abcd1234-0000", "cwd": str(graph.parent)}
    assert "eventlog.py wait" in hooks.stop(ev)["reason"]
    assert hooks.stop({**ev, "background_tasks": [{"id": "b1"}]}) is None
    assert eventlog.state(eventlog.LOG)["stop-guard"]["event"] == "waiting"
    assert hooks.stop({**ev, "background_tasks": [{"id": "b1"}], "last_assistant_message": "Stopping: owner question"}) is None
    assert eventlog.state(eventlog.LOG)["stop-guard"]["event"] == "stopped"         # parked, so resume skips it


def test_stuck_warns_on_the_third_identical_failure_and_opens_one_incident(tmp_path, monkeypatch):
    monkeypatch.setattr(hooks, "STUCK", tmp_path / "stuck.json")
    ev = {"session_id": "abcd1234-0", "tool_name": "Bash", "tool_input": {"command": "make"}, "error": "Exit code 2"}
    assert hooks.stuck(ev) is None and hooks.stuck({**ev, "tool_input": {"command": "make -j"}}) is None
    assert hooks.stuck({**ev, "tool_input": {"command": "make", "description": "build again"}}) is None
    assert "failed 3 times" in hooks.stuck(ev)["hookSpecificOutput"]["additionalContext"]
    assert hooks.stuck({**ev, "is_interrupt": True}) is None
    for _ in range(3):
        out = hooks.stuck(ev)
    assert "failed 6 times" in out["hookSpecificOutput"]["additionalContext"]
    assert [r["source"] for r in learn.open_incidents()] == ["stuck"]


def test_wait_returns_once_every_job_has_finished(tmp_path):
    log = tmp_path / "e.jsonl"
    eventlog.emit("g1", "launch", log=log)
    assert eventlog.wait(["g1"], timeout_min=0, log=log) == {}
    eventlog.emit("g1", "end", log=log, rc="0")
    assert eventlog.wait(["g1", "g2"], timeout_min=0, log=log).keys() == {"g1"}
    assert eventlog.wait(["g1"], log=log)["g1"]["rc"] == "0"
    with pytest.raises(SystemExit):                                  # a log= detail would leave the shared log
        eventlog.main(["emit", "g3", "end", "rc=0", f"log={tmp_path / 'job.log'}"])
    assert not (tmp_path / "job.log").exists()


def test_wait_ends_a_run_whose_worker_is_gone_but_not_one_still_in_line(tmp_path, monkeypatch):
    monkeypatch.setenv("SLOTS_DIR", str(tmp_path / "locks"))
    monkeypatch.setattr(eventlog, "LOST_S", 0)
    eventlog.emit("j", "queued", run="here", out="here.log")
    slots.request("j", "light", 1, 30, os.getpid(), root=tmp_path / "locks", mem=lambda: (15.7, 1.0), tid="here")
    assert eventlog.wait(["run:here"], timeout_min=0.005, poll_s=0.05) == {}
    slots.withdraw("here", tmp_path / "locks")                               # as when its worker is killed
    e = eventlog.wait(["run:here"], timeout_min=1, poll_s=0)["run:here"]
    assert (e["event"], e["rc"], e["out"]) == ("end", "lost", "here.log")


def test_wait_follows_one_run_a_task_or_events_since_a_time(tmp_path, monkeypatch):
    log = tmp_path / "e.jsonl"
    eventlog.emit("j", "end", log=log, rc="no-slot", run="old1")                # an earlier launch of the same job
    eventlog.emit("j", "queued", log=log, run="new2")
    assert eventlog.wait(["run:new2"], timeout_min=0, log=log) == {}           # the old end is another run's
    assert eventlog.wait(["j"], timeout_min=0, log=log) == {}
    eventlog.emit("j", "end", log=log, rc="0", run="new2")
    assert eventlog.wait(["run:new2"], timeout_min=0, log=log)["run:new2"]["rc"] == "0"
    assert eventlog.wait(["j"], timeout_min=0, log=log, since="2999-01-01") == {}
    monkeypatch.setattr(eventlog, "LOG", log)
    g = tmp_path / "tasks.json"
    g.write_text(json.dumps({"tasks": {"t": {"deps": []}}}), encoding="utf-8")
    taskgraph.claim(g, "t", "opus:1")
    assert eventlog.wait(["task:t"], timeout_min=0) == {}
    taskgraph.finish(g, "t", "done", "opus:1")
    assert eventlog.wait(["task:t"], timeout_min=0)["task:t"]["event"] == "done"
    for argv in (["wait", "--help"], ["wait", "-h"], ["--help"]):                 # help, never a job named -h
        with pytest.raises(SystemExit):
            eventlog.main(argv)
    with pytest.raises(SystemExit):
        taskgraph.main([str(g), "-h"])


def test_the_process_scan_sees_a_live_sessions_whole_command_line_and_not_an_ended_one(monkeypatch):
    import resume
    monkeypatch.setitem(resume.CFG, "session_adapter", "")
    mark = f"--resume=scan-{os.getpid()}-" + "x" * 5000
    child = subprocess.Popen([sys.executable, "-c", "input()", mark], stdin=subprocess.PIPE)
    try:
        assert mark in resume.running_cmdlines()
    finally:
        child.communicate(b"\n")
    assert mark not in resume.running_cmdlines()


def test_resume_finds_idle_sessions_skips_parked_ones_and_launches_once(graph, tmp_path, monkeypatch):
    import resume
    acct = tmp_path / "acct"
    tr = acct / "projects" / "p" / "abcd1234-full-id.jsonl"
    tr.parent.mkdir(parents=True)
    tr.write_text(json.dumps({"cwd": str(graph.parent)}) + "\n", encoding="utf-8")
    monkeypatch.setitem(resume.CFG, "account_dirs", [str(acct)])
    monkeypatch.setitem(resume.CFG, "resume_cmd", ["agent", "--resume", "{session}", "-p", "{prompt}"])
    monkeypatch.setitem(resume.CFG, "resume_env", {"AGENT_HOME": "{account}"})
    later = datetime.now() + timedelta(minutes=45)
    assert resume.due(graph) == []                                                 # active a moment ago
    monkeypatch.setattr(resume, "running_cmdlines", lambda: "agent --resume=abcd1234-full-id")
    assert resume.due(graph, later) == []                                          # quiet but still running
    monkeypatch.setattr(resume, "running_cmdlines", lambda: "")
    assert [(s, w) for s, _, _, w in resume.due(graph, later)] == [("abcd1234", "holds a")]
    eventlog.emit("stop-guard", "stopped", session="abcd1234", reason="owner question")
    assert resume.due(graph, later) == []                                          # parked with a reason
    eventlog.emit("g9", "end", rc="0")
    assert resume.due(graph, later)[0][0] == "abcd1234"                             # woken by a finished job
    launched = []
    monkeypatch.setattr(resume.subprocess, "Popen", lambda cmd, **k: launched.append((cmd, k["cwd"], k["env"])))
    monkeypatch.setitem(resume.CFG, "tasks", "")
    assert resume.graphs() == [graph]                                              # found from the session's cwd
    other = tmp_path / "other" / "tasks.json"
    other.parent.mkdir()
    other.write_text(json.dumps({"tasks": {"z": {"deps": []}}}), encoding="utf-8")
    taskgraph.claim(other, "z", "opus:ffff0000")
    assert resume.graphs() == sorted([graph, other])                               # and from a claim made anywhere
    assert resume.run(resume.graphs(), later) == "abcd1234" and resume.run([graph], later) is None
    (cmd, cwd, env), = launched
    assert cmd[:3] == ["agent", "--resume", "abcd1234-full-id"] and "handoff-auto-abcd1234.md" in cmd[4]
    assert cwd == str(graph.parent) and env["AGENT_HOME"] == str(acct)


def test_a_session_whose_folder_is_gone_does_not_block_the_next_one(graph, tmp_path, monkeypatch, capsys):
    import resume
    taskgraph.claim(graph, "b", "opus:beef0000")
    proj = tmp_path / "acct" / "projects" / "p"
    proj.mkdir(parents=True)
    now = datetime.now()
    for sid, cwd, idle in (("abcd1234", tmp_path / "gone", 60), ("beef0000", graph.parent, 90)):
        tr = proj / f"{sid}-full.jsonl"
        tr.write_text(json.dumps({"cwd": str(cwd)}) + "\n", encoding="utf-8")
        os.utime(tr, (now.timestamp() - idle * 60,) * 2)
    monkeypatch.setitem(resume.CFG, "account_dirs", [str(tmp_path / "acct")])
    monkeypatch.setitem(resume.CFG, "resume_cmd", [sys.executable, "-c", ""])
    monkeypatch.setattr(resume, "running_cmdlines", lambda: "")
    assert [d[0] for d in resume.due(graph, now)] == ["abcd1234", "beef0000"]
    assert resume.run([graph], now) == "beef0000"
    assert "abcd1234 not launched: its folder is gone" in capsys.readouterr().err


def test_upkeep_renews_live_sessions_claims_and_releases_ended_ones(graph, tmp_path, monkeypatch):
    import resume
    acct = tmp_path / "acct" / "projects" / "p"
    acct.mkdir(parents=True)
    monkeypatch.setitem(resume.CFG, "account_dirs", [str(tmp_path / "acct")])
    t0 = datetime.now().astimezone()
    taskgraph.claim(graph, "b", "opus:dead0000", 1, at=t0 - timedelta(hours=2))
    taskgraph.claim(graph, "d", "codex:nofile00", 1, at=t0 - timedelta(hours=2))   # no transcript: left alone
    for sid, idle_h in (("abcd1234", 0), ("dead0000", 2)):
        tr = acct / f"{sid}-full.jsonl"
        tr.write_text("{}\n", encoding="utf-8")
        os.utime(tr, (t0.timestamp() - idle_h * 3600,) * 2)
    assert resume.upkeep(graph, "claude --resume abcd1234-full", t0) == ["released b from opus:dead0000"]
    t = taskgraph.load(graph)
    assert t["b"]["status"] == "todo" and t["b"]["ended_by"] == "opus:dead0000" and "claim" not in t["b"]
    assert t["d"]["claim"]["agent"] == "codex:nofile00" and t["a"]["claim"]["agent"] == "opus:abcd1234"
    late = t0 + timedelta(hours=3.5)                                               # a's lease nearly over
    assert resume.upkeep(graph, "", late) == []                                    # not running: no renewal
    assert resume.upkeep(graph, "claude --resume abcd1234-full", late) == ["renewed a for opus:abcd1234"]
    assert taskgraph.load(graph)["a"]["claim"]["until"] == (late.astimezone() + timedelta(hours=4)).isoformat(
        timespec="seconds")


def test_upkeep_renewal_reads_the_clock_inside_the_lock(graph, tmp_path, monkeypatch):
    import resume
    acct = tmp_path / "acct" / "projects" / "p"
    acct.mkdir(parents=True)
    monkeypatch.setitem(resume.CFG, "account_dirs", [str(tmp_path / "acct")])
    (acct / "abcd1234-full.jsonl").write_text("{}", encoding="utf-8")
    tasks = taskgraph.load(graph)
    tasks["b"]["acceptance"] = {}
    taskgraph.save(graph, tasks)
    until = taskgraph.claim(graph, "b", "opus:abcd1234", 1 / 60)["until"]
    monkeypatch.setattr(taskgraph, "now", lambda: datetime.now().astimezone() + timedelta(minutes=2))   # lock wait
    assert "expired" in " ".join(resume.upkeep(graph, "claude --resume abcd1234-full"))
    assert taskgraph.load(graph)["b"]["claim"]["until"] == until


def test_resume_budget_and_a_finished_dependency_wakes_a_parked_session(graph, tmp_path, monkeypatch):
    import resume
    tr = tmp_path / "acct" / "projects" / "p" / "abcd1234-full-id.jsonl"
    tr.parent.mkdir(parents=True)
    tr.write_text("{}\n", encoding="utf-8")
    monkeypatch.setitem(resume.CFG, "account_dirs", [str(tmp_path / "acct")])
    monkeypatch.setattr(resume, "running_cmdlines", lambda: "")
    later = datetime.now() + timedelta(minutes=45)
    eventlog.emit("stop-guard", "stopped", session="abcd1234", reason="d waits on a")
    assert resume.due(graph, later) == []
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"tasks": {"z": {"deps": []}}}), encoding="utf-8")
    taskgraph.finish(other, "z", "done")                                           # another graph's task: still parked
    assert resume.due(graph, later) == []
    taskgraph.finish(graph, "b", "done")                                           # a task in its own graph
    assert resume.due(graph, later)[0][0] == "abcd1234"
    for _ in range(2):
        eventlog.emit("resume", "launched", session="x")
    monkeypatch.setitem(resume.CFG, "resume_max_per_day", 2)
    assert resume.run([graph], later) is None and resume.launched_today(later) == 2


def test_an_expired_claim_still_marks_the_session_as_working_the_graph(graph):
    t0 = datetime.now().astimezone()
    taskgraph.claim(graph, "b", "opus:eeee0000", 1, at=t0 - timedelta(hours=2))
    out = hooks.stop({"session_id": "eeee0000-1", "cwd": str(graph.parent)})
    assert out["decision"] == "block" and "you hold" not in out["reason"] and "free agent tasks: b." in out["reason"]


def test_stop_follows_a_session_after_it_ends_its_task_and_lets_it_go_when_nothing_is_left(graph):
    ev = {"session_id": "abcd1234-0000", "cwd": str(graph.parent)}
    taskgraph.finish(graph, "a", "done", "opus:abcd1234")
    assert taskgraph.load(graph)["a"]["ended_by"] == "opus:abcd1234"
    assert "free agent tasks: b, d." in hooks.stop(ev)["reason"]
    for t in "bd":
        taskgraph.finish(graph, t, "done", "rev")
    assert hooks.stop(ev) is None                                                  # only the student's task is left


def test_pre_compact_writes_a_snapshot_and_steers_the_summary(graph, tmp_path):
    tr = tmp_path / "t.jsonl"
    tr.write_text("\n".join(json.dumps(e) for e in [
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Running g12 dry run, log at x.log"}]}},
        {"type": "user", "message": {"content": "ok"}},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash"}]}}]), encoding="utf-8")
    out = hooks.pre_compact({"session_id": "abcd1234-0000", "cwd": str(graph.parent), "transcript_path": str(tr),
                             "trigger": "auto"})
    snap = (graph.parent / "handoff-auto-abcd1234.md").read_text(encoding="utf-8")
    assert "held by this session: a" in snap and "> Running g12 dry run" in snap and "handoff.md: missing" in snap
    assert isinstance(out, str) and "holds (a)" in out and "handoff-auto-abcd1234.md" in out
    assert hooks.pre_compact({"session_id": "ffff0000-1", "cwd": str(graph.parent)}) is None
    assert not (graph.parent / "handoff-auto-ffff0000.md").exists()


def test_session_points_only_a_graph_session_at_its_snapshot_after_compaction(graph, monkeypatch):
    import loop
    import memlint
    monkeypatch.setattr(loop, "main", lambda argv: print("status"))
    monkeypatch.setattr(memlint, "lint_entries", lambda: [])
    ev = {"source": "compact", "cwd": str(graph.parent)}
    text = hooks.session({**ev, "session_id": "abcd1234-0"})["hookSpecificOutput"]["additionalContext"]
    assert "handoff-auto-abcd1234.md" in text
    other = hooks.session({**ev, "session_id": "ffff0000-1"})["hookSpecificOutput"]["additionalContext"]
    assert "Just compacted" not in other


def test_comment_check_flags_long_docstrings_narration_and_density(monkeypatch):
    long_doc = 'def f(x):\n    """One.\n\n    Two.\n    Three.\n    """\n    return x\n'
    assert hooks.comment_problems("a.py", long_doc) == ["a 4-line docstring under `f`"]
    assert hooks.comment_problems("a.py", 'def f(x):\n    """One line."""\n    return x  # why: x is pinned\n') == []
    assert "narration" in hooks.comment_problems("a.js", "let a = 1;\n// changed from 2 after the review\n")[0]
    assert hooks.comment_problems("a.md", "# previously this was wrong") == []      # docs are not code
    dense = "\n".join(["# note"] * 6 + ["x = 1"] * 12)
    assert hooks.comment_problems("a.py", dense) == ["6 comment-only lines in 18 non-blank lines"]
    narrated = {"tool_input": {"file_path": "b.py", "new_string": "y = 2  # was fixed 8 Nov"}}
    assert hooks.comment_check(narrated) is None      # the owner has not asked for it
    monkeypatch.setitem(stackconfig.CFG, "settings", {"short_comments": True})
    out = hooks.comment_check(narrated)
    assert "Trim now" in out["hookSpecificOutput"]["additionalContext"]
    assert hooks.comment_check({"tool_input": {"file_path": "b.py", "new_string": "y = 2"}}) is None
    assert hooks.comment_problems("b.py", 'text = "  # previously enabled"') == []    # a mark inside a string
    assert hooks.comment_problems("b.py", r'text = "say \"  # previously enabled"') == []
    header = "\n".join([f"#define K{i} {i}" for i in range(6)] + [f"typedef int t{i};" for i in range(10)])
    assert hooks.comment_problems("a.h", header) == []
    assert learn.report(entries=[])["hits"] == {"L145": 1}


def test_session_status_works_without_lint_files(tmp_path, monkeypatch):
    import loop
    import memlint
    monkeypatch.setattr(loop, "main", lambda argv: print("status ok"))
    real = memlint.lint_entries
    monkeypatch.setattr(memlint, "lint_entries", lambda: real(tmp_path))
    text = hooks.session({})["hookSpecificOutput"]["additionalContext"]
    assert "status ok" in text and "Architecture lints" not in text


# ---- learning log ----
def test_findings_decisions_and_the_report(tmp_path):
    log, known = tmp_path / "l.jsonl", {"L1", "L2"}
    entries = [("L1", "a", "manual", "f", ""), ("L2", "b", "hooks.py", "f", "")]
    a = learn.finding("repoA", "should", "off-by-one in the window", "new", log)
    learn.finding("repoA", "blocker", "renamed key read by old name", "L1", log, known)
    learn.finding("repoB", "should", "renamed column", "L1", log, known)
    assert [r["id"] for r in learn.open_incidents(log)] == [a]
    with pytest.raises(SystemExit, match="not a lint id"):
        learn.decide(a, "lint", "L9", "new lint", log, known)
    for short in (["lint", "L1"], ["none"], ["none", "two", "words"]):
        with pytest.raises(SystemExit, match="CLI"):
            learn.main(["decide", a, *short])
    learn.decide(a, "widened", "L2", "same class as L2", log, known)
    learn.hit("L2", "x.py", log)
    learn.timing("g1", "medium", 30, 45, log)
    r = learn.report(log, entries=entries)
    assert r["open"] == [] and r["repeats"] == {"L1": 2} and r["hits"] == {"L2": 1}
    assert r["make_check"] == ["L1"] and r["enforced"] == (1, 2) and r["timing"] == {"medium": (1, 1.5)}
    assert "make a check: L1" in learn.summary(r)


def test_scan_turns_failed_jobs_and_fail_verdicts_into_incidents_once(tmp_path, monkeypatch):
    ev, log = tmp_path / "events.jsonl", tmp_path / "l.jsonl"
    t = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    ev.write_text("\n".join(json.dumps(e) for e in [
        {"t": t, "job": "g1", "event": "end", "rc": "0"}, {"t": t, "job": "g2", "event": "end", "rc": "oom"},
        {"t": t, "job": "g3", "event": "recorded", "verdict": "FAIL"},
        {"t": "2020-01-01T00:00:00", "job": "old", "event": "end", "rc": "1"}]), encoding="utf-8")
    assert len(learn.scan(ev, log)) == 2 and learn.scan(ev, log) == []
    assert {r["key"] for r in learn.open_incidents(log)} == {"g2|rc", "g3|FAIL"}
    ev.write_text(json.dumps({"t": t, "job": "g4", "event": "end", "rc": "1"}), encoding="utf-8")
    held = []
    monkeypatch.setattr(learn, "incident", lambda *a, **k: held.append(lock_held(f"{log}.lock")))
    learn.scan(ev, log)
    assert held == [True]                                                          # check-and-append under the lock


def test_status_learning_line_survives_a_held_scan_lock(tmp_path, monkeypatch):
    import loop
    import memlint
    monkeypatch.setattr(memlint, "lint_entries", lambda *a: [])
    monkeypatch.setattr(learn, "scan", lambda: (_ for _ in ()).throw(SystemExit("learning.jsonl.lock is held")))
    assert "scan skipped" in loop.learning_section()["line"]


def test_slot_release_records_expected_and_actual_minutes(tmp_path):
    sid, _ = slots.acquire("g5", "light", 0.1, 10, root=tmp_path, mem=lambda: (64, 60))
    assert slots.release(sid, root=tmp_path)
    t = [r for r in learn.records() if r["kind"] == "timing"]
    assert t[0]["job"] == "g5" and t[0]["expected_min"] == 10 and t[0]["actual_min"] < 1
    sid, _ = slots.acquire("g6", "light", 0.1, 1, root=tmp_path, mem=lambda: (64, 60))
    assert slots.holders(tmp_path, now=datetime.now() + timedelta(minutes=3)) == []     # an unowned overrun reclaimed on admission
    assert [r["actual_min"] >= 2.9 for r in learn.records() if r.get("job") == "g6"] == [True]
    sid, _ = slots.acquire("g7", "light", 0.1, 10, root=tmp_path, mem=lambda: (64, 60))
    assert slots.release(sid, root=tmp_path, rc="137")
    assert not [r for r in learn.records() if r.get("job") == "g7"]                   # a crash is not a fast run


def test_peaks_are_kept_for_failed_runs_and_the_highest_recent_one_counts():
    assert learn.peak_gb("sim") is None
    for gb, rc in ((1.0, 0), (6.0, 137), *[(2.0, 0)] * 5):
        learn.peak("sim", gb, rc)
    learn.peak("other", 9, 0)
    assert learn.peak_gb("sim") == 2.0 and learn.peak_gb("sim", last=6) == 6.0      # the OOM run, while recent


@pytest.fixture
def launcher(tmp_path, monkeypatch):
    import launch
    monkeypatch.setattr(slots, "ROOT", tmp_path / "locks")
    monkeypatch.setattr(slots, "memory_gb", lambda: (64.0, 60.0))
    (tmp_path / "job").mkdir()
    return launch, tmp_path / "job"


def run_events(run):
    return [e["event"] for e in eventlog.tail(0) if e.get("run") == run]


def test_launch_runs_under_a_slot_and_records_its_peak(launcher, capsys):
    launch, d = launcher
    (d / "alloc.py").write_text("x = bytearray(300 * 2 ** 20)\nprint('ok')\n", encoding="utf-8")
    argv = ["--fg", str(d), "alloc", "light", "0.5", "5", "1", "out/alloc.log", sys.executable, "alloc.py"]
    assert launch.main(argv) == 0
    run = capsys.readouterr().out.split()[0]
    end = eventlog.wait([f"run:{run}"], timeout_min=0)[f"run:{run}"]
    assert run_events(run) == ["queued", "started", "end"] and end["rc"] == "0"
    assert (d / "out" / "alloc.log").read_text(encoding="utf-8").split() == ["ok", "rc=0"]
    assert 0.25 < end["peak_gb"] < 2 and learn.peak_gb("alloc") == end["peak_gb"]  # the child's 300 MB, not ours
    assert slots.holders(slots.ROOT) == [] and slots.waiting(slots.ROOT) == []
    assert launch.size("alloc", "light", "0.1")[0] == round(end["peak_gb"] * launch.HEADROOM, 1)  # a low guess is raised
    assert launch.size("alloc", "light", "9") == (9.0, "") and launch.size("new", "medium", "auto")[0] == 3.0


def test_every_event_of_a_job_names_the_one_task_its_session_holds(launcher, tmp_path, monkeypatch, capsys):
    launch, d = launcher
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "aa69a346-2024-40c8")
    graph, soon = "D:/p/tasks.json", (datetime.now().astimezone() + timedelta(hours=1)).isoformat()
    argv = [str(d), "j", "light", "0.5", "5", "1", "j.log", sys.executable, "-c", "pass"]

    def claim(tid, event="claimed", agent="claude:aa69a346", until=soon):
        eventlog.emit("taskgraph", event, task=tid, agent=agent, tasks=graph, until=until)
    claim("other", agent="claude:bbbbbbbb")
    claim("old", until="2026-01-01T00:00:00+00:00")
    assert eventlog.held_task() == {}
    claim("fit-curve")
    assert launch.main(["--fg", *argv]) == 0
    run = capsys.readouterr().out.split()[0]
    mine = [e for e in eventlog.tail(0) if e.get("run") == run]
    assert [e["event"] for e in mine] == ["queued", "started", "end"]
    assert {(e["task"], e["tasks"]) for e in mine} == {("fit-curve", graph)}
    sent = []
    monkeypatch.setattr(launch.proc, "spawn", sent.append)
    launch.main(argv)
    worker = launch.parse(sent[0][2:])
    assert (worker.task, worker.tasks, worker.cmd) == ("fit-curve", graph, argv[7:])
    eventlog.main(["emit", "g3", "done"])
    assert eventlog.tail(1)[0]["task"] == "fit-curve"
    claim("second")
    assert eventlog.held_task() == {}                       # two held: a guess could credit the wrong one
    claim("second", event="released")
    claim("fit-curve", agent="claude:bbbbbbbb")             # taken over
    assert eventlog.held_task() == {}


def test_launch_refuses_a_run_whose_files_changed_while_it_queued(launcher, capsys):
    launch, d = launcher
    (d / "stage.py").write_text("v = 1\n", encoding="utf-8")
    (d / "run.sh").write_text("python -c 'import stage'\n", encoding="utf-8")
    a = launch.parse([str(d), "j", "light", "0.5", "5", "1", "j.log", "bash", "run.sh", "--pin-me-not"])
    with pytest.raises(SystemExit):
        launch.parse(["--pin", "nope.py", str(d), "j", "light", "0.5", "5", "1", "j.log", "bash", "run.sh"])
    (d.parent / "shared.py").write_text("", encoding="utf-8")
    a.pin = ["stage.py", "../shared.py"]                                        # imported by run.sh, not named
    pinned = launch.pins(a)
    assert sorted(Path(p).name for p in pinned) == ["run.sh", "shared.py", "stage.py"] and a.cmd[-1] == "--pin-me-not"
    (d / "stage.py").write_text("v = 2\n", encoding="utf-8")                   # edited while the job waited
    assert launch.work(a, "r1", pinned) == 1
    assert run_events("r1") == ["end"] and eventlog.tail(1)[0]["rc"] == "changed"
    assert "stage.py" in (d / "j.log").read_text(encoding="utf-8") and slots.holders(slots.ROOT) == []


WRAPPER = """import os, subprocess, sys
p = subprocess.Popen([sys.executable, "work.py"])
open("pid", "w").write(str(p.pid))
os._exit(int(sys.argv[1]))
"""


@pytest.mark.skipif(os.name != "nt", reason="job objects are Windows'")
def test_a_spawned_program_outlives_a_job_object_that_forbids_leaving_it(tmp_path):
    (tmp_path / "work.py").write_text("import os, sys, time\ntime.sleep(3)\n"
                                      "print(sys.argv[1], os.environ['ZZ_ENV'], os.getcwd(), flush=True)\n", encoding="utf-8")
    (tmp_path / "caller.py").write_text(
        f"import os, sys\nsys.path.insert(0, {str(Path(proc.__file__).parent)!r})\nimport proc\n"
        "with open('out.log', 'a') as log:\n"
        "    proc.spawn([sys.executable, 'work.py', 'a \"b\" %PATH%'], out=log, env=dict(os.environ, ZZ_ENV='x = 1'))\n",
        encoding="utf-8")
    k = proc._kernel32()
    job = k.CreateJobObjectW(None, None)
    caller = subprocess.Popen([sys.executable, "caller.py"], cwd=tmp_path, creationflags=0x4, stderr=subprocess.PIPE)
    try:
        assert k.AssignProcessToJobObject(job, int(caller._handle))
        k.NtResumeProcess(int(caller._handle))
        assert caller.communicate(timeout=90)[1] == b""
    finally:
        k.TerminateJobObject(job, 1)                                      # what a harness does to an idle session
        k.CloseHandle(job)
    for _ in range(100):
        if text := (tmp_path / "out.log").read_text():
            break
        time.sleep(0.2)
    assert text.split("\n")[0] == f'a "b" %PATH% x = 1 {tmp_path}'


@pytest.mark.skipif(os.name != "nt", reason="the process tree is only followed on Windows")
def test_a_launched_job_ends_with_its_last_process_not_its_first(launcher, monkeypatch):
    launch, d = launcher
    (d / "wrap.py").write_text(WRAPPER, encoding="utf-8")
    (d / "work.py").write_text("import time\nend = time.time() + 6\nwhile time.time() < end:\n    sum(range(10 ** 5))\n"
                               "open('done', 'w').close()\n", encoding="utf-8")
    a = launch.parse([str(d), "j", "light", "0.5", "5", "1", "j.log", sys.executable, "wrap.py", "15"])
    seen = []
    release = slots.release
    monkeypatch.setattr(slots, "release", lambda *b, **k: (seen.append((d / "done").exists()), release(*b, **k))[1])
    monkeypatch.setattr(launch.proc, "POLL_S", 0.5)
    monkeypatch.setattr(launch.proc, "IDLE_POLLS", 4)                       # busy for longer than an idle helper is given
    assert launch.work(a, "r3", {}) == 1
    assert seen == [True] and slots.holders(slots.ROOT) == []         # the slot was held until the work was done
    assert run_events("r3") == ["started", "outlived", "end"]
    end = eventlog.tail(1)[0]
    assert end["rc"] == "15" and end["left"] == 0                      # the first process's code, and nothing left


@pytest.mark.skipif(os.name != "nt", reason="the process tree is only followed on Windows")
def test_an_idle_helper_left_behind_does_not_hold_the_slot(launcher, monkeypatch):
    launch, d = launcher
    monkeypatch.setattr(launch.proc, "POLL_S", 0.2)
    monkeypatch.setattr(launch.proc, "IDLE_POLLS", 15)
    (d / "wrap.py").write_text(WRAPPER, encoding="utf-8")
    (d / "work.py").write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
    a = launch.parse([str(d), "j", "light", "0.5", "5", "1", "j.log", sys.executable, "wrap.py", "0"])
    start = time.monotonic()
    try:
        assert launch.work(a, "r4", {}) == 0 and time.monotonic() - start < 30
        assert slots.pid_alive(int((d / "pid").read_text()))           # left running, not killed
    finally:
        os.kill(int((d / "pid").read_text()), 9)
    assert eventlog.tail(1)[0]["left"] >= 1 and slots.holders(slots.ROOT) == []


@pytest.mark.skipif(os.name != "nt", reason="the process tree is only followed on Windows")
def test_cancelling_what_a_finished_first_process_left_behind_is_not_a_success(launcher, monkeypatch):
    launch, d = launcher
    monkeypatch.setattr(launch.proc, "POLL_S", 0.2)
    (d / "wrap.py").write_text(WRAPPER, encoding="utf-8")
    (d / "work.py").write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
    a = launch.parse([str(d), "j", "light", "0.5", "5", "1", "j.log", sys.executable, "wrap.py", "0"])
    flag = launch.cancel_flag("r5")
    emit = eventlog.emit

    def cancel_once_outlived(job, event, **kw):
        if event == "outlived":
            flag.parent.mkdir(parents=True)
            flag.touch()
        return emit(job, event, **kw)
    monkeypatch.setattr(eventlog, "emit", cancel_once_outlived)
    assert launch.work(a, "r5", {}) == 1 and eventlog.tail(1)[0]["rc"] == "cancelled"
    assert not slots.pid_alive(int((d / "pid").read_text())) and not flag.exists()


def test_launch_ends_loudly_without_a_slot(launcher, monkeypatch):
    launch, d = launcher
    monkeypatch.setattr(slots, "memory_gb", lambda: (64.0, 1.0))
    monkeypatch.setattr(launch, "WAIT_CAP_MIN", 0)
    a = launch.parse([str(d), "j", "light", "0.5", "5", "0", "j.log", sys.executable, "-c", "pass"])
    assert launch.work(a, "r2", {}) == 1 and eventlog.tail(1)[0]["rc"] == "no-slot"
    assert run_events("r2") == ["waiting", "end"]
    assert slots.waiting(slots.ROOT) == [] and "no slot within 0 min" in (d / "j.log").read_text(encoding="utf-8")


def test_queue_status_leaves_out_a_dead_launchers_ticket(tmp_path, monkeypatch):
    monkeypatch.setattr(eventlog, "LOG", tmp_path / "ev.jsonl")
    dead = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True)
    slots.request("gone", "light", 1, 30, int(dead.stdout), root=tmp_path, mem=lambda: (15.7, 1.0))
    assert slots.waiting(tmp_path) == [] and len(slots._tickets(tmp_path)) == 1  # hidden before any tick


def test_lints_for_ranks_by_rare_shared_words_and_named_files(tmp_path):
    mem = tmp_path / "mem"
    mem.mkdir()
    (mem / "code-lints-io.md").write_text(
        "- **L1 Heredocs break on backslashes.** A heredoc fed to python rereads escapes.\n"
        "- **L2 Name the encoding.** Every open names its encoding.\n"
        "- **L3 Launchers log.** run_job.sh creates its log folder.\n", encoding="utf-8")
    (mem / "architecture-lints.md").write_text("", encoding="utf-8")
    src = tmp_path / "run_job.sh"
    src.write_text("python - <<EOF\nprint(open('a').read())\nEOF\n", encoding="utf-8")
    ranked = [i for _, i, *_ in memlint.lints_for([src], shared=mem)]
    assert ranked[0] == "L3" and set(ranked[1:]) == {"L1", "L2"}                  # named file first
    assert memlint.lints_for([tmp_path / "new" / "run_job.sh"], shared=mem)[0][1] == "L3"   # not written yet


def test_owner_pause_lets_sessions_stop_and_resume_launch_nothing(graph, tmp_path, monkeypatch, capsys):
    import devloop
    import flags
    import loop
    import resume
    ev = {"session_id": "abcd1234-0000", "cwd": str(graph.parent)}
    devloop.main(["pause", "away", "today"])
    assert flags.get("pause")["reason"] == "away today" and hooks.stop(ev) is None
    monkeypatch.setitem(resume.CFG, "resume_cmd", ["agent"])
    monkeypatch.setattr(resume, "due", lambda p, now=None: [("abcd1234", None, 45, "holds a")])
    assert resume.run([graph]) is None
    devloop.main(["unpause"])
    def paused_mid_scan(p, now=None):
        devloop.main(["pause", "away", "today"])
        return [("abcd1234", None, 45, "holds a")]
    monkeypatch.setattr(resume, "due", paused_mid_scan)
    assert resume.run([graph]) is None
    loop.show({"flags": flags.active(), "tasks": {"error": "x"}, "jobs": {}, "machine": {"error": "x"},
               "memory": {"error": "x"}})
    assert "PAUSED pause (all)" in capsys.readouterr().out
    assert hooks.stop({**ev, "last_assistant_message": "Stopping: owner question"}) is None
    assert eventlog.state()["stop-guard"]["event"] == "stopped"                     # the reason still parks it
    for argv in (["pause", "--help"], ["unpause", "x"], ["pause", "--scope", "projct:x"], ["pause", "--for", "8"],
                 ["pause", "--for", "0m"], ["unpause", "--for", "8h"], ["pause", "--here", "--scope", "all"]):
        with pytest.raises(SystemExit):
            devloop.main(argv)
    assert flags.get("pause")["reason"] == "away today"
    devloop.main(["unpause"])
    assert flags.get("pause") is None and hooks.stop(ev)["decision"] == "block"
    assert [e["event"] for e in eventlog.tail(0) if e["job"] == "owner"] == ["set", "cleared"] * 2


def test_an_agent_scoped_pause_stops_that_session_or_registry_agent_only(graph, monkeypatch, capsys):
    import agents
    import devloop
    import handoffs
    import resume
    ev = {"session_id": "abcd1234-0000", "cwd": str(graph.parent)}
    monkeypatch.setitem(agents.CFG, "agents", {"rev": {"roles": ["reviewer"]}, "rev2": {"roles": ["reviewer"]}})
    monkeypatch.setitem(resume.CFG, "resume_cmd", ["agent"])
    monkeypatch.setattr(resume, "due", lambda p, now=None: [("abcd1234", None, 45, "holds a")])
    for scope in ("agent:opus", "agent:abcd1234", "agent:opus:abcd1234"):
        devloop.main(["pause", "--scope", scope])
        assert hooks.stop(ev) is None and resume.run([graph]) is None
        devloop.main(["unpause", "--scope", scope])
    devloop.main(["pause", "--scope", "agent:other"])
    assert hooks.stop(ev)["decision"] == "block"
    taskgraph.claim(graph, "b", "other:abcd1234")                                   # the same session, a second name
    assert hooks.stop(ev) is None and resume.run([graph]) is None
    devloop.main(["unpause", "--scope", "agent:other"])
    devloop.main(["pause", "--scope", "agent:rev", "its", "quota", "is", "for", "the", "release"])
    assert agents.for_role("reviewer") == ["rev2"]
    agents.main(["for", "reviewer"])
    assert "(rev paused: pause (agent:rev)" in capsys.readouterr().out
    devloop.main(["pause", "--scope", f"project:{graph.parent}"])
    assert agents.for_role("reviewer") == ["rev2"]                                  # a project pause is not an agent's
    devloop.main(["pause"])
    assert agents.for_role("reviewer") == []
    with pytest.raises(SystemExit, match="paused by the owner"):
        handoffs.send("r2", "rev2")
    devloop.main(["unpause"])
    with pytest.raises(SystemExit, match="paused by the owner"):
        handoffs.send("r1", "rev")
    with pytest.raises(SystemExit):
        devloop.main(["away", "--scope", "agent:rev"])
    assert "away is for all or a project" in capsys.readouterr().err


def test_flags_are_scoped_expire_and_fail_closed(graph, monkeypatch):
    import flags
    import resume
    here = flags.project_scope(graph)
    ev = {"session_id": "abcd1234-0000", "cwd": str(graph.parent)}
    flags.main(["set", "pause", "--scope", f"project:{graph.parent.parent / 'elsewhere'}", "other", "work"])
    assert hooks.stop(ev)["decision"] == "block"                                   # another project's pause
    flags.main(["set", "pause", "--scope", here, "--for", "30m", "this", "one"])
    assert hooks.stop(ev) is None
    monkeypatch.setitem(resume.CFG, "resume_cmd", ["agent"])
    monkeypatch.setattr(resume, "due", lambda p, now=None: [("abcd1234", None, 45, "holds a")])
    assert resume.run([graph]) is None
    later = datetime.now() + timedelta(minutes=31)
    assert flags.get("pause", (here,), later) is None and len(flags.active(later)) == 1   # expired; other stays
    monkeypatch.chdir(graph.parent)
    flags.main(["clear", "pause", "--here"])
    assert hooks.stop(ev)["decision"] == "block"
    monkeypatch.chdir(graph.parent.parent)                                          # no tasks.json above
    monkeypatch.setitem(hooks.CFG, "tasks", str(graph))
    with pytest.raises(SystemExit):
        flags.main(["set", "pause", "--here"])                                     # never the config's default
    flags.path().write_text("[]", encoding="utf-8")
    import loop
    assert loop.status(None)["flags"][0]["scope"] == "all" and flags.get("pause")
    flags.path().write_text("{broken", encoding="utf-8")
    assert flags.get("pause")["reason"] == "flags.json unreadable"                 # damaged: treated as paused


def test_devloop_runs_task_verbs_on_the_graph_above_the_cwd(graph, monkeypatch, capsys):
    import devloop
    monkeypatch.chdir(graph.parent)
    devloop.main(["claim", "b", "opus:ffff0000"])
    assert taskgraph.load(graph)["b"]["claim"]["agent"] == "opus:ffff0000"
    with pytest.raises(SystemExit):
        devloop.main(["nonsense"])


def test_status_says_what_is_missing_instead_of_failing(monkeypatch):
    import loop
    def missing(a):
        raise FileNotFoundError(2, "gone", "/x/.commit_schedule")
    monkeypatch.setattr(loop, "SECTIONS", [("tasks", lambda a: loop.tasks_section("")), ("timer", missing)])
    monkeypatch.setitem(loop.CFG, "modules", ["commit-queue"])
    r = loop.status(None)
    assert r["tasks"]["error"].startswith("none here yet") and r["timer"]["error"] == "not set up (/x/.commit_schedule missing)"


def test_agent_registry_orders_by_role_rank_and_rejects_bad_entries():
    import agents
    cfg = {"agents": {"a": {"roles": ["triage", "reviewer"]}, "b": {"roles": ["reviewer"], "channel": "thread x"},
                      "c": {"roles": ["writer"]}}}
    assert agents.for_role("reviewer", cfg) == ["b", "a"] and agents.for_role("search", cfg) == []
    assert agents.registry(cfg)["a"]["channel"] == ""
    for bad in ({"roles": "reviewer"}, {"roles": ["x"], "chanel": "typo"}, {"roles": []}, {"roles": [1]}, {"roles": [" "]}, {"roles": ["reviewer "]},
                ["reviewer"], None):
        with pytest.raises(ValueError):
            agents.registry({"agents": {"z": bad}})
    with pytest.raises(ValueError):
        agents.registry({"agents": [cfg["agents"]["a"]]})


def test_services_tick_restarts_a_crashed_daemon_not_a_stopped_one_and_runs_due_periodic(tmp_path, monkeypatch):
    import services
    from stalelock import try_lock
    lock, marker, out = tmp_path / "d.lock", tmp_path / "RUNNING", tmp_path / "ran.txt"
    started = []
    monkeypatch.setattr(services.proc, "spawn", lambda cmd, **k: started.append((cmd, k["cwd"])))
    write = [sys.executable, "-c", f"open(r'{out}', 'a').write('x'); print('said')"]
    monkeypatch.setitem(services.CFG, "services", {"p": {"start": write, "every_min": 15},
                                                   "d": {"start": ["daemon"], "cwd": str(tmp_path), "lock": "d.lock",
                                                         "marker": "RUNNING"}})
    held = try_lock(lock)
    marker.write_text("")
    assert services.view()["d"] == "alive" and services.tick() == ["p"] and started == [] and out.read_text() == "x"
    assert "said" in (tmp_path / "service-p.log").read_text()
    held.close()
    assert services.state("d", services.CFG["services"]["d"]) == "down"
    now = datetime.now()
    assert services.tick(now) == ["d"] and started == [(["daemon"], tmp_path)] and out.read_text() == "x"
    marker.unlink()
    assert services.view(now)["d"] == "stopped" and services.tick(now + timedelta(minutes=15)) == ["p"]
    assert started == [(["daemon"], tmp_path)] and out.read_text() == "xx"
    assert services.tick(now + timedelta(minutes=20)) == []
    tick_lock = try_lock(tmp_path / "tick.lock")
    assert services.tick(now + timedelta(hours=1)) is None
    with pytest.raises(SystemExit, match="tick is running"):
        services.start(["d"])
    tick_lock.close()
    services.start(["d"])
    assert started[-1] == (["daemon"], tmp_path)
    monkeypatch.setitem(services.CFG["services"], "bad", {"start": ["false"], "every_min": 1})
    monkeypatch.setattr(services, "_start", lambda n, s, now=None: 1 / 0 if n == "bad" else None)
    assert services.tick(now + timedelta(hours=2)) == ["p"]
    assert any(e.get("name") == "bad" and e["event"] == "error" for e in eventlog.tail(5))


def test_services_registry_refuses_bad_entries(monkeypatch):
    import services
    for bad in ({"start": ["x"]}, {"start": ["x"], "lock": "l", "every_min": 5}, {"start": "x", "every_min": 5},
                {"start": ["x"], "marker": "m", "every_min": 5}, {"start": ["x"], "every_min": 0}, {"start": [], "lock": "l"},
                {"start": ["x"], "lock": "l", "evry_min": 1}, ["x"], {"start": ["x"], "lock": "l", "marker": ""},
                {"start": [""], "every_min": 5}, {"start": ["x"], "every_min": True}, {"start": ["x"], "every_min": float("nan")}):
        with pytest.raises(ValueError):
            services.registry({"services": {"z": bad}})
    with pytest.raises(ValueError, match="name"):
        services.registry({"services": {"a/b": {"start": ["x"], "every_min": 5}}})
    with pytest.raises(SystemExit):
        services.main(["tick", "--help"])
    monkeypatch.setitem(services.CFG, "services", {"z": {"start": ["x"]}})
    with pytest.raises(SystemExit, match="services.z"):
        services.main(["list"])
    monkeypatch.setattr(eventlog, "LOG", eventlog.LOG.parent / "new" / "events.jsonl")
    monkeypatch.setitem(services.CFG, "services", {})
    assert services.tick() == []


def test_handoffs_are_recorded_by_the_sender_expire_unanswered_and_show_in_status(monkeypatch, capsys, tmp_path):
    import handoffs
    import loop
    monkeypatch.setitem(handoffs.agents.CFG, "agents", {"rev": {"roles": ["reviewer"]}})
    t0 = datetime(2026, 12, 10, 12, 0)
    line = handoffs.send("o7-review", "rev", task="o7", due_min=45, now=t0)
    script = (Path(handoffs.CFG["tools_dir"]) / "eventlog.py").as_posix()
    assert shlex.split(line) == ["python", script, "emit", "handoff-o7-review", "end", "findings=N"]
    with pytest.raises(SystemExit, match="still sent"):
        handoffs.send("o7-review", "rev", now=t0)
    with pytest.raises(SystemExit, match="no agent"):
        handoffs.send("x", "other")
    assert handoffs.pending(t0 + timedelta(minutes=44)) == {"o7-review": "sent"}
    assert handoffs.pending(t0 + timedelta(minutes=45)) == {"o7-review": "expired"}
    eventlog.emit("handoff-o7-review", "end", findings=3)
    assert handoffs.wait(["o7-review", "o7-review"], now=t0) == "o7-review: end\no7-review: end"
    handoffs.mark("o7-review", "replied")
    assert handoffs.wait(["o7-review"]) == "o7-review: replied"
    assert eventlog.state()["handoff-o7-review"]["event"] == "end"
    assert handoffs.pending(t0 + timedelta(hours=2)) == {"o7-review": "replied"}
    r = loop.status(None)
    assert r["handoffs"] == [("o7-review", "replied")]
    with pytest.raises(SystemExit, match="can become triaged, failed"):
        handoffs.mark("o7-review", "quota")
    handoffs.mark("o7-review", "triaged", "3 fixed")
    assert handoffs.pending() == {} and handoffs.load()["o7-review"]["note"] == "3 fixed"
    with pytest.raises(SystemExit, match="can become nothing"):
        handoffs.mark("o7-review", "replied")
    with pytest.raises(SystemExit, match="already used"):
        handoffs.send("o7-review", "rev")
    (tmp_path / "tasks.json").write_text("{}")
    monkeypatch.chdir(tmp_path)
    handoffs.main(["send", "o7-second", "rev", "--task", "o7", "--due", "30m", "check", "the", "diff"])
    assert handoffs.load()["o7-second"]["graph"].endswith("/tasks.json")                # the graph above the cwd
    monkeypatch.setattr(handoffs.taskgraph, "project_tasks", lambda cwd, default=True: None)
    with pytest.raises(SystemExit, match="no tasks.json above"):
        handoffs.main(["send", "o7-other", "rev", "--task", "o7"])
    assert handoffs.load()["o7-second"]["note"] == "check the diff"
    handoffs.mark("o7-second", "failed", "HTTP 400")
    handoffs.mark("o7-second", "replied")                                   # the reply came after all
    handoffs.mark("o7-second", "triaged", "late: 1 fixed")
    handoffs.send("o7-third", "rev", now=t0)
    for argv in (["mark", "o7-review", "done"], ["mark", "nope", "replied"], ["send", "a", "rev", "--due", "0m"],
                 ["wait", "nope"], ["send", "o2 review", "rev"], ["send", "", "rev"], ["nope"]):
        with pytest.raises(SystemExit):
            handoffs.main(argv)
    handoffs.main(["list"])
    assert "o7-third: expired | rev review" in capsys.readouterr().out


def test_a_quota_reply_takes_the_agent_out_of_service_and_its_role_fails_over(monkeypatch):
    import agents
    import handoffs
    import loop
    monkeypatch.setitem(agents.CFG, "agents", {"a": {"roles": ["reviewer"]}, "b": {"roles": ["triage", "reviewer"]}})
    t0 = datetime(2026, 12, 10, 12, 0)
    assert agents.for_role("reviewer", now=t0) == ["a", "b"]
    handoffs.send("r1", "a", now=t0)
    handoffs.mark("r1", "quota", "limit resets 17:00", now=t0, hours=5)
    assert agents.for_role("reviewer", now=t0 + timedelta(hours=4)) == ["b"]
    assert agents.for_role("reviewer", now=t0 + timedelta(hours=5)) == ["a", "b"]
    assert agents.downs(t0)["a"]["reason"] == "limit resets 17:00"
    agents.main(["down", "b", "--for", "30m", "HTTP", "400"])
    assert loop.status(None)["agents"][0][0] == "b"
    assert agents.for_role("triage") == []
    agents.main(["up", "b"])
    assert agents.for_role("triage") == ["b"]
    handoffs.send("r2", "a")
    with pytest.raises(SystemExit):
        handoffs.main(["mark", "r2", "replied", "--for", "1h"])
    handoffs.main(["mark", "r2", "failed", "--for", "1h", "HTTP 400 every turn"])
    assert agents.for_role("reviewer") == ["b"]
    handoffs.send("r3", "b")
    handoffs.main(["mark", "r3", "failed", "one bad run"])
    assert agents.for_role("reviewer") == ["b"]
    handoffs.send("r4", "b")
    monkeypatch.setitem(agents.CFG, "agents", {"a": {"roles": ["reviewer"]}})
    with pytest.raises(SystemExit):
        handoffs.mark("r4", "quota")                                              # b left the registry
    assert handoffs.load()["r4"]["state"] == "sent"
    for bad in ("", " a", "a b"):
        with pytest.raises(ValueError):
            agents.registry({"agents": {bad: {"roles": ["reviewer"]}}})
    for argv in (["down", "zz"], ["down", "a", "--for", "0m"], ["up"], ["for"], ["up", "aa"], ["up", "--help"]):
        with pytest.raises(SystemExit):
            agents.main(argv)


def test_live_overrun_keeps_heavy_exclusion_and_views_never_prune(tmp_path, monkeypatch):
    import loop
    mem = lambda: (32, 24)
    sid, _ = slots.acquire("first", "heavy", 1, 5, os.getpid(), tmp_path, mem)
    path = tmp_path / "slots" / f"{sid}.json"
    h = json.loads(path.read_text())
    h["start"] = (datetime.now() - timedelta(minutes=11)).isoformat()
    path.write_text(json.dumps(h))
    assert "overdue" in loop.machine_section(tmp_path, mem, lambda: {})["slots"][0]
    assert not slots.acquire("second", "heavy", 1, 5, root=tmp_path, mem=mem)[0]
    monkeypatch.setattr(slots, "pid_alive", lambda pid: False)
    loop.machine_section(tmp_path, mem, lambda: {})
    assert path.exists() and (tmp_path / "heavy").exists()
    assert slots.acquire("second", "heavy", 1, 5, root=tmp_path, mem=mem)[0]


def test_status_marks_a_slot_asleep_only_for_sleeps_after_it_started(tmp_path):
    import loop
    mem = lambda: (32, 24)
    sid, _ = slots.acquire("sim", "light", 1, 600, os.getpid(), tmp_path, mem)
    path = tmp_path / "slots" / f"{sid}.json"
    h = json.loads(path.read_text())
    now = datetime.now().replace(microsecond=0)
    h["start"] = (now - timedelta(hours=1)).isoformat()
    path.write_text(json.dumps(h))
    before, during = (now - timedelta(hours=3), now - timedelta(hours=2)), (now - timedelta(minutes=50), now - timedelta(minutes=20))
    assert loop.machine_section(tmp_path, mem, lambda: {}, sleep=lambda: [before])["slots"][0].endswith("sim")
    assert loop.machine_section(tmp_path, mem, lambda: {}, sleep=lambda: [during, before])["slots"][0].endswith(
        f"sim (asleep {during[0]:%m-%d %H:%M}-{during[1]:%H:%M})")
    xml = ("<Data Name='SleepTime'>2026-12-23T18:13:01.1114086Z</Data><Data Name='WakeTime'>2026-12-23T20:00:26.93Z</Data>"
           "<Data Name='SleepDuration'>8798</Data>")
    [(s, w)] = loop.sleeps(run=lambda *a, **k: subprocess.CompletedProcess(a, 0, stdout=xml), nt=True)
    assert (w - s).total_seconds() == 6445 and s == datetime(2026, 12, 23, 18, 13, 1, tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
    assert loop.sleeps(run=lambda *a, **k: (_ for _ in ()).throw(OSError("no wevtutil")), nt=True) == []
    assert loop.sleeps(run=None, nt=False) == []


def test_sweep_resumes_by_case_and_code_drops_a_torn_row_and_guards_registered_runs(tmp_path):
    import sweep
    src = tmp_path / "model.py"
    src.write_text("a = 1\n")
    code, out = sweep.code_hash(src), tmp_path / "out" / "results.jsonl"
    cases = [{"w": 1, "t": 300}, {"t": 300, "w": 2}]
    assert sweep.case_key({"w": 1, "t": 300}) == sweep.case_key({"t": 300, "w": 1}) != sweep.case_key(cases[1])
    for c in cases:
        sweep.save(out, sweep.case_key(c), code, {"peak": c["w"]})
    out.write_text(out.read_text() + '{"key": "x", "co')    # killed mid-append
    done = sweep.finished(out, code)
    assert set(done) == {sweep.case_key(c) for c in cases} and out.read_text().endswith("\n")
    src.write_text("a = 2\n")
    assert sweep.finished(out, sweep.code_hash(src)) == {}    # changed code: every case runs again
    with pytest.raises(SystemExit):
        sweep.finished(out, code, registered=True)
    assert len(sweep.finished(out, code, registered=True, allow_resume=True)) == 2
    assert eventlog.state()["sweep"]["event"] == "resumed"
    assert sweep.finished(tmp_path / "none.jsonl", code, registered=True) == {}
    with pytest.raises(SystemExit):    # rows from older code still mark a registered run as started
        sweep.finished(out, sweep.code_hash(src), registered=True)
    assert sweep.case_key({"mesh": tmp_path / "m.msh"}) == sweep.case_key({"mesh": str(tmp_path / "m.msh")})


def test_park_and_budget_survive_rotation_and_concurrent_reservations(monkeypatch):
    import resume
    import resumestate
    from concurrent.futures import ThreadPoolExecutor
    now = datetime.now()
    eventlog.emit("earlier", "end")
    eventlog.emit("stop-guard", "stopped", session="parked")
    monkeypatch.setattr(eventlog, "ROTATE_BYTES", 1)
    for i in range(3):
        eventlog.emit("noise", "progress")
    assert resumestate.parked(resumestate.read(), "parked", "g")
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(lambda sid: bool(resumestate.reserve(sid, "g", now, 1, 30)), ("a", "b"))) == 1
    eventlog.emit("later", "end")
    assert not resumestate.parked(resumestate.read(), "parked", "g")
    assert resume.launched_today(now) == 1 and resume.launched_today(now + timedelta(days=1)) == 0


def test_other_harness_uses_activity_file_and_explicit_live_ids(graph, tmp_path, monkeypatch):
    import resume
    activity = tmp_path / "heartbeat"
    activity.touch()
    plugin = tmp_path / "adapter.py"
    plugin.write_text(f"""def transcripts(prefix):
    return [{str(activity)!r}] if 'abcd1234-full'.startswith(prefix) else []
def identity(path):
    return 'abcd1234-full', {str(graph.parent)!r}, 'custom'
def running():
    return ['abcd1234-full']
""")
    monkeypatch.setitem(resume.CFG, "session_adapter", str(plugin))
    later = datetime.now() + timedelta(hours=1)
    assert graph in resume.graphs(later) and not resume.due(graph, later)
    monkeypatch.setattr(resume.adapter(), "running", lambda: [])
    monkeypatch.setitem(resume.CFG, "resume_cmd", ["start", "{session}", "{account}"])
    monkeypatch.setattr(resume.proc, "spawn", lambda *a, **k: (_ for _ in ()).throw(OSError("spawn failed")))
    with pytest.raises(OSError, match="spawn failed"):
        resume.run([graph], later)
    assert not resume.launched_today(later)
    seen = []                                   # production passes no time, so the stamp is read under the lock
    with monkeypatch.context() as m:
        m.setattr(resume, "datetime", type("Clock", (), {"now": staticmethod(lambda: later)}))
        m.setattr(resume.resumestate, "reserve", lambda *a: seen.append(a[2]))
        assert resume.run([graph]) is None and seen == [None]
    calls = []
    monkeypatch.setattr(resume.proc, "spawn", lambda cmd, **kw: calls.append(cmd))
    assert resume.run([graph], later) == "abcd1234"
    assert calls == [["start", "abcd1234-full", "custom"]]


def test_release_hook_paths_are_stable_and_repeatable(tmp_path):
    import install

    tools = tmp_path / "release root" / "bin"
    settings, changed = install.hooks_wanted({}, tools)
    assert changed and install.hooks_wanted(settings, tools) == (settings, False)
    for entries in settings["hooks"].values():
        assert all(f'"{tools.as_posix()}/hooks.py"' in e["hooks"][0]["command"] for e in entries)
    assert f'"{tools.as_posix()}/gitguard.py"' in install.git_hook_text(tools, "pre-commit")
    other = {"type": "command", "command": "mine.sh"}
    settings["hooks"]["PreToolUse"][0]["hooks"].append(other)
    with_plugin, changed = install.hooks_wanted({**settings, "enabledPlugins": {install.PLUGIN: True}}, tools)
    assert changed and with_plugin["hooks"] == {"PreToolUse": [{"matcher": "Bash|PowerShell", "hooks": [other]}]}
    assert install.hooks_wanted({"enabledPlugins": {install.PLUGIN: True}}, tools)[1] is False


def test_orchestration_extension_is_off_unless_installed_and_the_project_opts_in(graph, monkeypatch, capsys):
    import devloop
    import flags
    import stackconfig
    monkeypatch.chdir(graph.parent)
    monkeypatch.setitem(stackconfig.CFG, "away_powers", ["resend-review"])
    monkeypatch.setitem(stackconfig.CFG, "modules", [])
    monkeypatch.setitem(stackconfig.CFG, "orchestration", [])
    with pytest.raises(SystemExit):
        flags.main(["set", "away", "--here"])
    assert "orchestration-ext" in capsys.readouterr().err
    monkeypatch.setitem(stackconfig.CFG, "skills_dir", str(Path(stackconfig.__file__).parents[1]))
    with pytest.raises(SystemExit, match="not installed"):
        devloop.main(["inbox"])
    monkeypatch.setitem(stackconfig.CFG, "modules", [stackconfig.EXT])
    with pytest.raises(SystemExit, match="no project is listed"):
        devloop.main(["ps"])
    with pytest.raises(SystemExit):
        flags.main(["set", "away", "--here"])                                    # installed, project not listed
    monkeypatch.setitem(stackconfig.CFG, "orchestration", [str(graph.parent)])
    flags.main(["set", "away", "--here", "lunch"])
    here = (flags.project_scope(graph),)
    assert flags.can("resend-review", here)
    monkeypatch.chdir(graph.parent.parent)                                        # outside the opted-in project
    assert flags.can("resend-review", here) is None


def test_devloop_core_onboard_and_dashboard_smoke(tmp_path, monkeypatch, capsys):
    import devloop
    import stackconfig
    cfg_path = tmp_path / ".devstack.json"
    monkeypatch.setenv("DEVSTACK_CONFIG", str(cfg_path))
    for k, v in stackconfig.load(cfg_path).items():    # in place: modules hold `from stackconfig import CFG`
        monkeypatch.setitem(stackconfig.CFG, k, v)
    monkeypatch.setattr(stackconfig, "ext_tools", lambda name=None: None)
    import resume
    monkeypatch.setattr(resume, "graphs", lambda now=None: [])
    monkeypatch.setattr(resume, "transcripts", lambda prefix="": [])
    assert devloop.main(["detect", "--no-processes", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["config"]["configured"] is False
    assert devloop.main(["dashboard", "--once"]) == 0
    assert "inbox" in json.loads(capsys.readouterr().out)


@pytest.mark.parametrize("call", ["eventlog.emit(k, 'tick', n=i, pad='x' * 200)", "learn.hit(k, i, sys.argv[2])"])
def test_records_written_at_the_same_moment_all_arrive(tmp_path, call):
    code = f"import eventlog, learn, sys\nk = sys.argv[1]\nfor i in range(150): {call}"
    jobs = [subprocess.Popen([sys.executable, "-c", code, str(k), str(tmp_path / "log.jsonl")], cwd=Path(eventlog.__file__).parent,
                             env={**os.environ, "EVENTLOG": str(tmp_path / "log.jsonl")})
            for k in range(4)]
    assert [j.wait(60) for j in jobs] == [0] * 4
    got = [json.loads(line) for line in (tmp_path / "log.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len({(e.get("job") or e["lint"], str(e.get("n", e.get("where")))) for e in got}) == len(got) == 600


def test_a_record_is_written_even_while_its_lock_stays_held(tmp_path, monkeypatch):
    log = tmp_path / "held.jsonl"
    with stalelock.FileLock(f"{log}.append"):
        stalelock.append_line(log, "x", wait_s=0.2)
    assert log.read_text(encoding="utf-8") == "x\n"


def test_a_task_the_owner_put_off_leaves_the_queue_until_its_date_or_a_new_question(tmp_path):
    import loop
    import taskgraph as tg
    p = tmp_path / "tasks.json"
    tg.add(p, "pick-pass-mark", "agree the pass mark for the run")
    tg.edit_doc(p, questions.ask, "pick-pass-mark", "approve", "Accept the pass mark of 75%?", "", "yes: three papers use it")
    assert loop.tasks_section(p)["student"] == ["pick-pass-mark: (approve) Accept the pass mark of 75%?"]
    tg.edit_doc(p, questions.later, "pick-pass-mark", "wait for Feb 2999-02-01")
    t = tg.load(p)["pick-pass-mark"]
    assert t["later"] == {"why": "wait for Feb", "until": "2999-02-01"} and tg.ready(tg.load(p)) == []
    assert tg.deferred(t, "2999-01-31") and not tg.deferred(t, "2999-02-01")
    assert loop.tasks_section(p)["later"] == ["pick-pass-mark (2999-02-01)"] and loop.owner_tasks(p) == {}
    for start in (lambda: tg.claim(p, "pick-pass-mark", "a"), lambda: tg.set_status(p, "pick-pass-mark", "running")):
        with pytest.raises(SystemExit, match="put it off: wait for Feb"):
            start()
    tg.edit_doc(p, questions.later, "pick-pass-mark", "not now")
    assert tg.deferred(tg.load(p)["pick-pass-mark"], "9999-01-01")
    for bad in ("", "2999-02-01"):
        with pytest.raises(SystemExit, match="owner's words"):
            tg.edit_doc(p, questions.later, "pick-pass-mark", bad)
    tg.edit_doc(p, questions.ask, "pick-pass-mark", "approve", "Accept the pass mark of 70%?", "", "yes: three papers use it")
    assert tg.ready(tg.load(p)) == ["pick-pass-mark"]


@pytest.mark.skipif(os.name != "nt", reason="terminal windows are a Windows matter")
def test_programs_started_from_the_background_open_no_window(tmp_path):
    import proc
    seen = tmp_path / "seen.txt"
    look = ("import ctypes, pathlib, sys; k, u = ctypes.windll.kernel32, ctypes.windll.user32; "
            "pathlib.Path(sys.argv[1]).write_text(f'{bool(k.GetConsoleCP())} {bool(u.IsWindowVisible(k.GetConsoleWindow()))}')")
    proc.spawn([sys.executable, "-c", "import subprocess, sys; subprocess.run(sys.argv[1:])", sys.executable, "-c", look, str(seen)])
    for _ in range(150):
        if seen.exists() and seen.read_text():
            break
        time.sleep(0.2)
    assert seen.read_text() == "True False"      # it has a console to share, and nobody sees it
