"""Run a command under a RAM slot, detached, with a run id that `eventlog.py wait run:<id>` follows (behaviour: README.md).

CLI: python launch.py [--pin FILE]... [--fg] [--task ID] <dir> <job> <light|medium|heavy> <GB|auto> <expected_min> <wait_min> <log> <cmd...>
"""
import argparse
import ctypes
import hashlib
import json
import math
import os
import sys
import traceback
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dispatch  # noqa: E402
import eventlog  # noqa: E402
import learn  # noqa: E402
import proc  # noqa: E402
import slots  # noqa: E402
import stackconfig  # noqa: E402

DEFAULT_GB = {"light": 1.0, "medium": 3.0, "heavy": 8.0}
HEADROOM = 1.25
HASH_MAX_BYTES = 100 * 2 ** 20  # bigger inputs are pinned by size and mtime: hashing them twice would delay the run


def parse(argv):
    ap = argparse.ArgumentParser(prog="launch.py", description=__doc__.splitlines()[0])
    ap.add_argument("--pin", action="append", default=[], help="a file the run reads that cmd doesn't name (repeat)")
    ap.add_argument("--fg", action="store_true", help="run in this process instead of detaching")
    ap.add_argument("--priority", choices=tuple(dispatch.HEAD_START_MIN), help="over the project's setting")
    ap.add_argument("--task", help="the task this job is for (default: the one task the session holds)")
    ap.add_argument("--tasks", help=argparse.SUPPRESS)
    ap.add_argument("--run", help=argparse.SUPPRESS)
    ap.add_argument("--pinned", help=argparse.SUPPRESS)
    for name in ("dir", "job", "cls", "gb", "expected_min", "wait_min", "log"):
        ap.add_argument(name)
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.error("no command to run")
    if a.cls not in slots.LIMIT:
        ap.error(f"class must be one of {sorted(slots.LIMIT)}")
    if missing := [p for p in a.pin if not Path(a.dir, p).is_file()]:
        ap.error(f"--pin files not found under {a.dir}: {missing}")
    return a


def fingerprint(path):
    p = Path(path)
    st = p.stat()
    if st.st_size > HASH_MAX_BYTES:
        return f"{st.st_size}:{st.st_mtime_ns}"
    return hashlib.sha256(p.read_bytes()).hexdigest()


def pins(a):
    """{path: fingerprint} of each file under dir the command names, and each --pin file wherever it is."""
    root = Path(a.dir).resolve()
    files = {f for p in a.cmd if (f := Path(a.dir, p).resolve()).is_file() and f.is_relative_to(root)}
    files |= {Path(a.dir, p).resolve() for p in a.pin}
    return {str(f): fingerprint(f) for f in sorted(files)}


def size(job, cls, gb):
    """(GB to reserve, why): a measured peak plus headroom, capped at what the machine can reserve, beats a lower guess."""
    seen = learn.peak_gb(job)
    cap = max(0.0, math.floor((slots.memory_gb()[0] - slots.effective_limits()["os_reserve_gb"]) * 10) / 10)
    want = min(round(seen * HEADROOM, 1), cap) if seen else None
    if gb == "auto":
        return (want, f"{job} peaked at {seen} GB") if want is not None else (DEFAULT_GB[cls], "no measured peak yet: class default")
    if want is not None and want > float(gb):
        return want, f"raised from {gb} GB: {job} peaked at {seen} GB"
    return float(gb), ""


def main(argv):
    a = parse(argv)
    if a.run:
        return work(a, a.run, json.loads(a.pinned))
    a.priority = a.priority or stackconfig.setting("priority", a.dir)
    run, pinned = uuid.uuid4().hex[:8], pins(a)
    a.gb, why = size(a.job, a.cls, a.gb)
    link = {"task": a.task} if a.task else eventlog.held_task()
    a.task, a.tasks = link.get("task"), link.get("tasks")
    eventlog.emit(a.job, "queued", run=run, cls=a.cls, ram_gb=a.gb, out=str(Path(a.dir, a.log)), dir=str(Path(a.dir).resolve()),
                  pinned=len(pinned), **linked(a), agent=os.environ.get("CLAUDE_CODE_SESSION_ID"))
    print(run)
    print(f"{a.job}: {a.cls}, {a.gb} GB{f' ({why})' if why else ''}, {len(pinned)} files pinned; "
          f"wait with `eventlog.py wait run:{run}`", file=sys.stderr)
    if a.fg:
        return work(a, run, pinned)
    try:
        proc.spawn([sys.executable, str(Path(__file__).resolve()), "--run", run, "--pinned", json.dumps(pinned), "--priority", a.priority,
                    *(x for k, v in linked(a).items() for x in (f"--{k}", v)), a.dir,
                    a.job, a.cls, str(a.gb), a.expected_min, a.wait_min, a.log, *a.cmd])
    except OSError:
        eventlog.emit(a.job, "end", rc="launch-error", run=run, **linked(a))
        raise
    return 0


def linked(a):
    """The task this job is for, as each of its events names it."""
    return {k: v for k in ("task", "tasks") if (v := getattr(a, k))}


def cancel_flag(run):
    """The file whose existence asks this run's worker to stop."""
    return slots.ROOT / "cancel" / run


WAIT_CAP_MIN = 720    # shortcut: a fixed 12 h cap on waiting past wait_min; make it a flag if a job needs longer


def work(a, run, pinned):
    log, sid, late, flag = Path(a.dir, a.log), None, {}, cancel_flag(run)
    log.parent.mkdir(parents=True, exist_ok=True)

    def end(rc, note=None, **details):
        if note:
            log.write_text(note + "\n", encoding="utf-8")
        flag.unlink(missing_ok=True)
        eventlog.emit(a.job, "end", rc=str(rc), run=run, out=str(log), **linked(a), **details)
        return 0 if rc == 0 else 1

    def outlived(rc, left):
        if not late:
            eventlog.emit(a.job, "outlived", run=run, rc=str(rc), left=left, **linked(a))
        late["left"] = left
    try:
        tid, why = dispatch.request(a.job, a.cls, a.gb, a.expected_min, os.getpid(), root=slots.ROOT, mem=slots.memory_gb,
                                    tid=run, priority=a.priority)
        if not tid:
            return end("no-slot", f"no slot: {why}")
        sid = dispatch.wait(tid, float(a.wait_min), root=slots.ROOT, mem=slots.memory_gb, withdraw=False)
        if not sid and not flag.exists():  # keep its place in line and say so, rather than requeue at the back
            eventlog.emit(a.job, "waiting", run=run, ticket=tid, minutes=a.wait_min, **linked(a))
            sid = dispatch.wait(tid, max(WAIT_CAP_MIN - float(a.wait_min), 0), root=slots.ROOT, mem=slots.memory_gb)
        if not sid and flag.exists():
            return end("cancelled", "cancelled while it waited")
        if not sid:
            return end("no-slot", f"no slot within {max(WAIT_CAP_MIN, float(a.wait_min)):g} min; relaunch when RAM frees")
        if changed := [p for p, f in pinned.items() if not Path(p).is_file() or fingerprint(p) != f]:
            slots.release(sid, root=slots.ROOT, rc="changed")
            return end("changed", f"not started: changed after launch, relaunch to run them: {changed}", changed=changed)
        eventlog.emit(a.job, "started", run=run, slot=sid, **linked(a))
        keep_awake()
        with open(log, "w", encoding="utf-8") as out:
            rc, peak = proc.run_measured([proc.exe(a.cmd[0]), *a.cmd[1:]], a.dir, out, outlived,
                                         stop=None if a.fg else flag.exists)  # Ctrl-C stops a foreground run
        if flag.exists() and (rc or late):
            rc = "cancelled"
        with open(log, "a", encoding="utf-8") as out:
            out.write(f"rc={rc}\n")
        slots.release(sid, root=slots.ROOT, rc=str(rc))
        if peak is not None:
            learn.peak(a.job, peak, rc)
        return end(rc, peak_gb=None if peak is None else round(peak, 2), **late)
    except Exception:  # noqa: BLE001  a launch that dies must still say so in its log and the event log
        with open(log, "a", encoding="utf-8") as out:
            out.write(traceback.format_exc())
        if sid:
            slots.release(sid, root=slots.ROOT, rc="launch-error")
        return end("launch-error")


def keep_awake():
    if os.name == "nt":   # cleared by Windows when this process exits
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
