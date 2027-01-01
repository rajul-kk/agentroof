"""Queue heavy commands so several agents or terminals never run one machine out of memory (behaviour: README.md).

CLI: jobq run [--wait] [--gb N] [--min N] [--priority high|normal|low] [--name NAME] [--task ID] [--pin FILE]... <command...>
   | jobq status | wait <id>... [--timeout-min N] | cancel <id>
"""
import argparse
import re
import shutil
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eventlog  # noqa: E402
import launch  # noqa: E402
import proc  # noqa: E402
import slots  # noqa: E402

CANCEL_WAIT_MIN = 1    # a waiting job looks at its ticket every 30 s


def parse(argv):
    ap = argparse.ArgumentParser(prog="jobq", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="verb", required=True)
    r = sub.add_parser("run", help="queue a command; it starts when its memory fits and outlives this shell")
    r.add_argument("--wait", action="store_true", help="stay until it ends, print the end of its output, return its result")
    r.add_argument("--gb", type=float, help="memory it needs (default: its measured peak, or 3 before the first run)")
    r.add_argument("--min", type=float, help="minutes you expect it to take (default: its measured time, or 30 before the first run)")
    r.add_argument("--priority", choices=tuple(slots.HEAD_START_MIN), help="an hour's head start, or an hour back (default: the project's setting)")
    r.add_argument("--name", help="its peak memory and time are remembered under this name (default: folder and command)")
    r.add_argument("--task", help="the task it is for (default: the one task the session holds)")
    r.add_argument("--pin", action="append", default=[], help="don't start if this file changes while waiting (repeat)")
    r.add_argument("cmd", nargs=argparse.REMAINDER, help="the program and its arguments")
    sub.add_parser("status", help="what runs and what waits")
    w = sub.add_parser("wait", help="block until these jobs end; exit 0 only if all succeeded")
    w.add_argument("ids", nargs="+")
    w.add_argument("--timeout-min", type=float, default=720)
    sub.add_parser("cancel", help="stop a waiting or running job at once").add_argument("id")
    a = ap.parse_args(argv)
    if a.verb == "run":
        a.cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
        if not a.cmd:
            r.error("no command to run")
        if not shutil.which(proc.exe(a.cmd[0])):
            r.error(f"{a.cmd[0]!r} is not a program; for shell syntax use: jobq run bash -c '...'")
    return a


def run(a):
    words = [Path(c).stem for c in a.cmd if not c.startswith("-")][:2]
    name = a.name or re.sub(r"[^\w.-]+", "-", "-".join([Path.cwd().name, *words]))
    gb, _ = launch.size(name, "medium", "auto" if a.gb is None else a.gb)
    cls = next((c for c in ("light", "medium") if gb <= launch.DEFAULT_GB[c]), "heavy")
    took = launch.learn.minutes(name)
    minutes = a.min if a.min is not None else 30 if took is None else max(1, round(took * launch.HEADROOM, 1))
    log = eventlog.LOG.parent / "logs" / f"{name}-{uuid.uuid4().hex[:8]}.log"
    print(f"output: {log}", file=sys.stderr)
    code = launch.main([*(x for p in a.pin for x in ("--pin", p)), *(["--fg"] if a.wait else []), *(["--priority", a.priority] if a.priority else []),
                        *(["--task", a.task] if a.task else []), str(Path.cwd()), name, cls, str(gb),
                        str(minutes), "60", str(log), *a.cmd])
    if a.wait and log.exists():
        print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]))
    return code


def status():
    total, free = slots.memory_gb()
    print(f"{free:.1f} of {total:.1f} GB memory free")
    for h in slots.holders(slots.ROOT, prune=False):
        print(f"  running  {h['id']}  {h['ram_gb']:4.1f} GB  {h['job']}  since {h['start']}{slots.holder_label(h)}")
    for t in slots.waiting(slots.ROOT):
        print(f"  waiting  {t['id']}  {t['ram_gb']:4.1f} GB  {t['job']}")
    return 0


def last_event(run_id):
    mine = [e for e in eventlog.tail(0) if e.get("run") == run_id]
    if not mine:
        raise SystemExit(f"no jobq job {run_id} in {eventlog.LOG}")
    return mine[-1]


def wait(ids, timeout_min):
    for i in ids:
        last_event(i)
    done = eventlog.wait([f"run:{i}" for i in ids], timeout_min, poll_s=5)
    for i in ids:
        e = done.get(f"run:{i}")
        print(f"{i} {e['job']}: rc={e['rc']}, peak {e.get('peak_gb')} GB, output {e.get('out')}" if e else f"{i}: not finished")
    return 0 if len(done) == len(ids) and all(e["rc"] == "0" for e in done.values()) else 1


def cancel(run_id):
    e = last_event(run_id)
    if e["event"] == "end":
        raise SystemExit(f"{run_id} already ended: rc={e['rc']}")
    flag = launch.cancel_flag(run_id)
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.touch()
    slots.withdraw(run_id, slots.ROOT)
    done = eventlog.wait([f"run:{run_id}"], CANCEL_WAIT_MIN, poll_s=1).get(f"run:{run_id}")
    flag.unlink(missing_ok=True)
    if not done:
        raise SystemExit(f"{run_id} ({e['job']}) gave no answer; its launcher is gone, or it runs in a terminal (Ctrl-C there)")
    print(f"{run_id} {done['job']}: rc={done['rc']}")
    return 0


def main(argv=None):
    a = parse(sys.argv[1:] if argv is None else argv)
    if a.verb == "run":
        return run(a)
    if a.verb == "wait":
        return wait(a.ids, a.timeout_min)
    return cancel(a.id) if a.verb == "cancel" else status()


if __name__ == "__main__":
    sys.exit(main())
