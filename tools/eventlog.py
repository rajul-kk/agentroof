"""Append-only event log shared by every job, scheduler and session (behaviour: README.md).

CLI: python eventlog.py state | tail [n] | emit <job> <event> [key=value ...]
                       | wait <job|run:id|task:id>... [--timeout-min N] [--since ISO-time]
"""
import json
import os
import sys
import time
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from proc import pid_alive
from stackconfig import CFG
from stalelock import append_line

LOG = Path(os.environ.get("EVENTLOG", CFG["events_log"]))
ROTATE_BYTES = 5 * 1024 * 1024
FINISHED = {"end", "run-end", "recorded", "downloaded", "failed"}
TASK_ENDS = {"done", "dropped"}


def emit(job, event, log=None, **details):
    log = Path(log or LOG)
    rec = {"t": datetime.now().isoformat(timespec="seconds"), "job": job, "event": event, **details}
    if log == LOG:
        import resumestate
        try:
            resumestate.observe(rec)
        except (OSError, ValueError, KeyError, TypeError, SystemExit) as exc:
            # A broken resume store must not swallow the completion that other waiters need.
            print(f"resume state update failed: {exc}", file=sys.stderr)
    append_line(log, json.dumps(rec, default=str), ROTATE_BYTES)
    return rec


def tail(n=20, log=None, tail_bytes=1 << 20):
    log = Path(log or LOG)
    try:
        st = log.stat()
        return list(_read(log, n, tail_bytes, st.st_size, st.st_mtime_ns))
    except FileNotFoundError:
        return []


@lru_cache(maxsize=4)    # one status reads the log 22 times; any append changes the size in the key
def _read(log, n, tail_bytes, size, _mtime):
    with open(log, "rb") as fh:
        fh.seek(max(0, size - tail_bytes))
        data = fh.read().decode("utf-8", errors="replace")
    lines = data.splitlines()
    if size > tail_bytes:
        lines = lines[1:]                     # the first line may be cut
    out = []
    for line in lines[-n:] if n else lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def state(log=None):
    """{job: its last event} over the log's tail."""
    last = {}
    for r in tail(0, log):
        last[r["job"]] = r
    return last


def matches(target, e):
    """Whether event `e` belongs to `target`: a job name, `run:<id>` (one launch) or `task:<id>` (a task-graph task)."""
    if target.startswith("run:"):
        return e.get("run") == target[4:]
    if target.startswith("task:"):
        return e.get("job") == "taskgraph" and e.get("task") == target[5:]
    return e.get("job") == target


def held_task(sid=None):
    """{"task", "tasks"} the session holds, from the log's claims; empty when it holds none, or several and a guess could be wrong."""
    me, held = (sid or os.environ.get("CLAUDE_CODE_SESSION_ID", ""))[:8], {}
    for e in tail(0) if me else ():
        if e.get("job") != "taskgraph" or not e.get("task"):
            continue
        key = e.get("tasks"), e["task"]
        if e["event"] in ("claimed", "renewed"):
            held.pop(key, None)
            if str(e.get("agent")).split(":")[-1][:8] == me and e.get("until"):
                held[key] = datetime.fromisoformat(e["until"])
        elif e["event"] in TASK_ENDS | {"released"}:
            held.pop(key, None)
    live = [key for key, until in held.items() if until > datetime.now().astimezone()]
    return {"tasks": live[0][0], "task": live[0][1]} if len(live) == 1 else {}


def ends(target, e):
    return e.get("event") in (TASK_ENDS if target.startswith("task:") else FINISHED)


LOST_S = 60    # a worker is between two records for less than this, even on a busy machine


def wait(targets, timeout_min=720, poll_s=30, log=None, since=None):
    """{target: last event since `since`} once every target has ended, or those ended by the timeout.

    A queued run whose worker is gone (killed, or the machine restarted) is ended here with rc=lost."""
    end, missing = time.monotonic() + timeout_min * 60, {}
    while True:
        last = {}
        for e in tail(0, log):
            if since and e.get("t", "") < since:
                continue
            for t in targets:
                if matches(t, e):
                    last[t] = e
        done = {t: e for t, e in last.items() if ends(t, e)}
        if len(done) == len(targets) or time.monotonic() >= end:
            return done
        for t, e in last.items():
            if not t.startswith("run:") or t in done or has_worker(t[4:]):
                missing.pop(t, None)
            elif time.monotonic() - missing.setdefault(t, time.monotonic()) >= LOST_S:
                emit(e["job"], "end", log, rc="lost", run=t[4:], out=e.get("out"))
        time.sleep(poll_s)


def has_worker(run):
    """Whether a live process holds this run's place in the queue or its slot (one file each, by dispatch.py and slots.py)."""
    for kind in ("queue", "slots"):
        f = Path(os.environ.get("SLOTS_DIR", CFG["slots_dir"]), kind, f"{run}.json")
        try:
            if pid_alive(json.loads(f.read_text(encoding="utf-8"))["pid"]) is not False:
                return True
        except (OSError, ValueError, KeyError):    # none, or being replaced
            continue
    return False


def main(argv):
    cmd = argv[0] if argv else "state"
    if cmd in ("-h", "--help"):
        raise SystemExit(__doc__)
    if cmd == "state":
        s = state()
        if not s:
            print(f"no events in {LOG}")
        for job, r in sorted(s.items()):
            print(f"{r['t']}  {job:20s} {r['event']}  " + json.dumps({k: v for k, v in r.items() if k not in ('t', 'job', 'event')}))
    elif cmd == "tail":
        for r in tail(int(argv[1]) if len(argv) > 1 else 20):
            print(json.dumps(r))
    elif cmd == "emit":
        details = dict(kv.split("=", 1) for kv in argv[3:])
        if "log" in details:
            sys.exit("emit: log= would name the event log itself; call the detail something else (out=)")
        print(emit(argv[1], argv[2], **{**({} if "task" in details else held_task()), **details}))
    elif cmd == "wait":
        import argparse
        ap = argparse.ArgumentParser(prog="eventlog.py wait")
        ap.add_argument("targets", nargs="+", help="job names, run:<id> or task:<id>")
        ap.add_argument("--timeout-min", type=float, default=720)
        ap.add_argument("--since", help="ignore events before this local ISO time, e.g. 2026-12-10T05:00")
        a = ap.parse_args(argv[1:])
        done = wait(a.targets, a.timeout_min, since=a.since)
        for t in a.targets:
            print(json.dumps(done.get(t, {"target": t, "event": "still running at timeout"})))
        sys.exit(0 if len(done) == len(a.targets) else 1)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
