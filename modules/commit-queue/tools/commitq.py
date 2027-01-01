"""Commits that land at a human pace: a queue of file snapshots per repo, and one timer that commits and pushes them.

CLI: python commitq.py add <folder> "<message>" <path | rm:path>...    snapshot these files now as the repo's next commit
                     | run                                            the timer; one at a time, `add` starts it
Each folder in the config's `commit_schedule` (or that folder itself) holds one repo's plan.json (format: README.md).
"""
import heapq
import itertools
import json
import os
import random
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))    # the core tools
import eventlog  # noqa: E402
import houserules  # noqa: E402
import hooks  # noqa: E402
import memlint  # noqa: E402
import proc  # noqa: E402
import receipts  # noqa: E402
import stackconfig  # noqa: E402
from stalelock import FileLock, lock_held, try_lock, write_atomic  # noqa: E402

ROOT = Path(os.environ.get("COMMIT_SCHEDULE", stackconfig.CFG["commit_schedule"]))
LOG, RUNNING, WATCHES = ROOT / "timer.log", ROOT / "TIMER_RUNNING", ROOT / "watches.json"
RESCAN_S, IDLE_MIN, RETRY_MIN = 60, 5, 1
MAX_FILES = 30    # a commit is one finished piece of work; the cap only catches a whole folder queued by mistake
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)    # under pythonw each git.exe would flash a console window


def log(event, msg, where=None, **details):
    """One line in the timer's log and the folder's, and a shared event whose name is one of a fixed few."""
    for f in {LOG, where or LOG}:
        with Path(f).open("a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    eventlog.emit("timer" if where is None else f"timer:{Path(where).parent.name}", event, msg=msg, **details)


def git(repo, *args, env=None):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=600, env=env, creationflags=NOWIN, check=False)
    return r.returncode, (r.stdout + r.stderr).strip()


def told(repo, *args):
    """What git printed; a failure stops the queueing."""
    code, out = git(repo, *args)
    if code:
        raise SystemExit(f"git {args[0]} failed: {out}")
    return out


def commit(repo, c, index):
    """Commit the queued snapshots through an index of their own, so nothing else staged or edited is swept in."""
    index.unlink(missing_ok=True)
    env = {**os.environ, "GIT_INDEX_FILE": str(index)}
    try:
        code, out = git(repo, "read-tree", "HEAD", env=env)
        if code:
            return False, f"read-tree failed: {out}"
        for path, blob in c["blobs"].items():
            if blob is None:                       # queued as rm:<path>
                code, out = git(repo, "update-index", "--force-remove", "--", path, env=env)
            else:
                code, out = git(repo, "update-index", "--add", "--cacheinfo", f"{blob[0]},{blob[1]},{path}", env=env)
            if code:
                return False, f"update-index failed for {path}: {out}"
        code, _ = git(repo, "diff", "--cached", "--quiet", env=env)
        if code == 0:
            return True, "nothing to commit for these snapshots (skipped)"
        code, out = git(repo, "commit", "-q", "-m", c["msg"], env=env)
        if code:
            return False, f"commit failed: {out}"
    finally:
        index.unlink(missing_ok=True)
    git(repo, "reset", "-q", "--", *c["blobs"])
    return True, git(repo, "log", "-1", "--format=%h %ad", "--date=iso")[1]


def push(plan):
    """Fast-forward each [local, remote] pair in plan["push"] to origin; never forces. Returns (all ok, log text)."""
    ok, parts = True, []
    for local, remote in plan.get("push", []):
        code, out = git(plan["repo"], "push", "-q", "origin", f"refs/heads/{local}:refs/heads/{remote}")
        ok = ok and code == 0
        parts.append(f"{local}->{remote} {'ok' if code == 0 else 'FAILED: ' + (out.splitlines()[-1] if out else '')}")
    return ok, "; ".join(parts)


def quiet(now, window):
    """True inside the [start, end) hour window, which may wrap midnight."""
    h = now.hour + now.minute / 60
    lo, hi = window
    if lo == hi:
        return False
    return lo <= h < hi if lo < hi else h >= lo or h < hi


def end_of_quiet(now, window):
    """The next time the quiet window [start, end) closes."""
    end = now.replace(hour=int(window[1]), minute=int(window[1] % 1 * 60), second=0, microsecond=0)
    return end if end > now else end + timedelta(days=1)


def push_gap(plan):
    """plan["push_gap_h"] as (lo, hi) hours with 0 < lo <= hi, or None when the plan pushes by commit count."""
    g = plan.get("push_gap_h")
    if g is None:
        return None
    if not (isinstance(g, list) and len(g) == 2 and all(isinstance(x, (int, float)) for x in g) and 0 < g[0] <= g[1]):
        raise ValueError(f"push_gap_h must be [lo, hi] hours with 0 < lo <= hi, got {g!r}")
    return tuple(g)


class CommitTask:
    def __init__(self, folder):
        self.dir, self.key, self.lock = Path(folder), ("commit", str(folder)), None
        self.log = self.dir / "commit.log"

    def run(self, now, commit=commit, push=push):
        """Do what is due; return when to run next."""
        if self.lock is None:
            self.lock = try_lock(self.dir / "lock")
            if self.lock is None:
                return now + timedelta(minutes=RETRY_MIN)      # an old scheduler still owns the folder
            log("owned", "timer owns this folder", self.log)
        plan = json.loads((self.dir / "plan.json").read_text(encoding="utf-8-sig"))
        st_path = self.dir / "state.json"
        st = json.loads(st_path.read_text(encoding="utf-8")) if st_path.exists() else {"next": 0}
        st.setdefault("unpushed", 1 if st.get("push_pending") else 0)
        st.setdefault("push_after", random.randint(*plan.get("push_every", (1, 2))))
        window = plan.get("quiet_hours", [1.0, 9.0])
        gap_h = push_gap(plan)
        if not gap_h:
            st.pop("push_due", None)                           # a clock from an earlier push_gap_h never carries over
        elif not st.get("push_due"):                           # clock starts: commits left unpushed go out at once
            st["push_due"] = (now if st["unpushed"] else now + timedelta(hours=random.uniform(*gap_h))
                              ).isoformat(timespec="seconds")
        if quiet(now, window):
            nxt = end_of_quiet(now, window)
        else:
            due = datetime.fromisoformat(st["due"]) if st.get("due") else now
            committed = None                                   # None: nothing due; True / False: commit ok / failed
            if st["next"] < len(plan["commits"]) and now >= due:
                committed = self._commit_one(plan, st, now, commit)
            nxt = (self._clock_push if gap_h else self._count_push)(plan, st, now, committed, push, gap_h)
        st["push_pending"] = st["unpushed"] > 0
        st_path.write_text(json.dumps(st, indent=1), encoding="utf-8")
        return nxt

    def _commit_one(self, plan, st, now, commit):
        """Make the next queued commit; on success schedule the one after it (gap_min). Returns ok."""
        c = plan["commits"][st["next"]]
        ok, info = commit(plan["repo"], c, self.dir / "snapshot.index")
        log("committed" if ok else "commit-failed", f"commit {st['next'] + 1}/{len(plan['commits'])} {'ok' if ok else 'FAILED (retry)'}: {c['msg']} | {info}", self.log,
            **{k: c[k] for k in ("task", "tasks") if k in c})
        if ok:
            st["next"] += 1
            st["unpushed"] += 1
            st["due"] = (now + timedelta(minutes=random.uniform(*plan["gap_min"]))).isoformat(timespec="seconds")
        return ok

    def _count_push(self, plan, st, now, committed, push, _gap_h):
        """Default: push after a random push_every (1 to 2) commits, and whenever the queue runs empty."""
        if committed is False:
            return now + timedelta(minutes=IDLE_MIN)
        if committed:
            if st["unpushed"] >= st["push_after"] or st["next"] >= len(plan["commits"]):
                self._push(plan, st, push)
            else:
                log("push-held", f"push held: {st['unpushed']} of {st['push_after']} commits", self.log)
            log("commit-due", f"next commit due {st['due']}", self.log)
            return datetime.fromisoformat(st["due"])
        if st["next"] < len(plan["commits"]):
            return datetime.fromisoformat(st["due"]) if st.get("due") else now
        if st["unpushed"]:                                     # queue empty and commits left unpushed (a push failed)
            self._push(plan, st, push)
            return now + timedelta(minutes=RETRY_MIN if st["unpushed"] else IDLE_MIN)
        return now + timedelta(minutes=IDLE_MIN)

    def _clock_push(self, plan, st, now, committed, push, gap_h):
        """push_gap_h: push when push_due passes, then draw the next one; a failed push is retried at commit pace (gap_min)."""
        if committed:
            log("commit-due", f"next commit due {st['due']}", self.log)
        push_due = datetime.fromisoformat(st["push_due"])    # overdue with nothing to push stays overdue: the next commit goes at once
        if st["unpushed"] and now >= push_due:
            self._push(plan, st, push)
            if st["unpushed"]:
                push_due = now + timedelta(minutes=random.uniform(*plan["gap_min"]))
                log("push-retry", f"push failed: retry at {push_due:%Y-%m-%dT%H:%M:%S}", self.log)
            else:
                push_due = now + timedelta(hours=random.uniform(*gap_h))
                log("push-due", f"next push due {push_due:%Y-%m-%dT%H:%M:%S}", self.log)
            st["push_due"] = push_due.isoformat(timespec="seconds")
        wake = [now + timedelta(minutes=IDLE_MIN)] if committed is False else []
        if committed is not False and st["next"] < len(plan["commits"]):
            wake.append(datetime.fromisoformat(st["due"]) if st.get("due") else now + timedelta(minutes=IDLE_MIN))
        if st["unpushed"]:
            wake.append(push_due)
        return min(wake) if wake else now + timedelta(minutes=IDLE_MIN)

    def _push(self, plan, st, push):
        ok, info = push(plan)
        log("pushed" if ok else "push-failed", f"push ({st['unpushed']} commits): {info}", self.log)
        if ok:
            st["unpushed"], st["push_after"] = 0, random.randint(*plan.get("push_every", (1, 2)))


class WatchTask:
    def __init__(self, spec):
        self.spec, self.key = spec, ("watch", spec["id"])

    def run(self, now):
        s = self.spec
        r = subprocess.run(s["check"], cwd=s.get("cwd"), capture_output=True, text=True, timeout=120, creationflags=NOWIN)
        if r.returncode != 0:
            return now + timedelta(seconds=s.get("every_s", 300))
        out = open(s["log"], "a") if s.get("log") else subprocess.DEVNULL  # noqa: SIM115
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        p = subprocess.Popen(s["then"], cwd=s.get("cwd"), stdout=out, stderr=subprocess.STDOUT, creationflags=flags)
        log("watch-started", f"watch {s['id']}: condition met, started pid {p.pid}: {s['then']}")
        mark_started(s["id"], p.pid, now)
        return None


def load_watches():
    """The watch list; a file being edited or malformed counts as empty (logged) so commits keep running."""
    try:
        return json.loads(WATCHES.read_text(encoding="utf-8")) if WATCHES.exists() else []
    except (OSError, ValueError) as exc:
        log("watches-unreadable", f"watches.json unreadable, ignored this round: {exc}")
        return []


def mark_started(wid, pid, now):
    ws = load_watches()
    for w in ws:
        if w["id"] == wid:
            w["started"], w["pid"] = now.isoformat(timespec="seconds"), pid
    WATCHES.write_text(json.dumps(ws, indent=1), encoding="utf-8")


def discover():
    """Every task that should exist now: jagged-mode folders (this one and its subfolders) and unstarted watches."""
    tasks = []
    for d in [ROOT] + sorted(p for p in ROOT.iterdir() if p.is_dir()):
        try:
            if "gap_min" in json.loads((d / "plan.json").read_text(encoding="utf-8-sig")):
                tasks.append(CommitTask(d))
        except (OSError, ValueError):
            continue
    tasks += [WatchTask(w) for w in load_watches() if "started" not in w]
    return tasks


class Heap:
    """Min-heap of (due, seq, task); seq breaks ties so tasks are never compared. One entry per task key."""

    def __init__(self):
        self.h, self.keys, self.seq = [], set(), itertools.count()

    def add(self, due, task):
        heapq.heappush(self.h, (due, next(self.seq), task))
        self.keys.add(task.key)

    def pop(self):
        due, _, task = heapq.heappop(self.h)
        self.keys.discard(task.key)
        return due, task

    def peek(self):
        return self.h[0][0] if self.h else None


def run():
    """The timer: sleep until the earliest due task, at most a minute, so new folders and watches are picked up."""
    me = try_lock(ROOT / "timer.lock")
    if me is None:
        return
    RUNNING.write_text("delete this file to stop the timer\n", encoding="utf-8")
    heap = Heap()
    log("start", "timer start")
    while RUNNING.exists():
        now = datetime.now()
        for t in discover():
            if t.key not in heap.keys:
                heap.add(now, t)
        while heap.h and heap.peek() <= datetime.now():
            _, task = heap.pop()
            try:
                nxt = task.run(datetime.now())
            except Exception as exc:  # noqa: BLE001  one task's failure must not stop the others
                log("error", f"{task.key}: ERROR {type(exc).__name__}: {exc}")
                nxt = datetime.now() + timedelta(minutes=IDLE_MIN)
            if nxt is not None:
                heap.add(nxt, task)
        nearest = heap.peek()
        wait = RESCAN_S if nearest is None else min(RESCAN_S, max(1.0, (nearest - datetime.now()).total_seconds()))
        time.sleep(wait)
    log("stopped", "TIMER_RUNNING removed: stopped")


def add(folder, msg, *paths):
    """Append one commit to the folder's plan, and start the timer if none runs."""
    if msg.startswith("-") or not 1 <= len(paths) <= MAX_FILES:    # a mistyped --list once queued an empty commit
        raise SystemExit(f'usage: commitq.py add <folder> "<msg>" <path>... (no flags; 1 to {MAX_FILES} paths)')
    plan_path = (ROOT / folder).resolve() / "plan.json"
    with FileLock(plan_path, 60):    # two agents queueing at once would drop each other's commit
        append(plan_path, msg, paths)
    if "gap_min" in json.loads(plan_path.read_text(encoding="utf-8-sig")) and not lock_held(ROOT / "timer.lock"):
        exe = Path(sys.executable).with_name("pythonw.exe")    # no console window
        proc.spawn([str(exe if exe.is_file() else sys.executable), str(Path(__file__).resolve()), "run"], cwd=str(ROOT))
        print("timer started")


def append(plan_path, msg, paths):
    """Snapshot each path into the repo's object store, and add them to the plan as its next commit."""
    plan = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    repo = plan["repo"]
    if why := houserules.message_problem(msg, repo):
        raise SystemExit(f"message: {why}")
    blobs = {}
    for p in paths:
        if p.startswith("rm:"):
            p = in_repo(repo, p[3:])
            queued = any((c.get("blobs") or {}).get(p) for c in plan["commits"])  # added by an earlier queued commit
            if told(repo, "ls-files", "--", p) != p and not queued:  # a folder would be a silent no-op commit
                raise SystemExit(f"not one tracked or queued file: {p}")
            blobs[p] = None
            continue
        p = in_repo(repo, p)
        full = Path(repo) / p
        if not full.is_file():
            raise SystemExit(f"not a file: {full}")
        refuse_unlinted(plan, full, p)
        listed = told(repo, "ls-files", "-s", "--", p)
        if why := houserules.file_problem(p, repo, bool(listed)):
            raise SystemExit(why)
        mode = "100755" if listed.startswith("100755") else "100644"
        blobs[p] = [mode, told(repo, "hash-object", "-w", "--", p)]
    check_reviewed(repo, blobs)
    plan["commits"].append({"msg": msg, "blobs": blobs, "queued": datetime.now().isoformat(timespec="seconds"),
                            **eventlog.held_task()})
    write_atomic(plan_path, json.dumps(plan, indent=1))    # a crash mid-write must not truncate the queue
    print(f"queued {len(plan['commits'])}: {msg} ({len(blobs)} files)")


def in_repo(repo, path):
    """The path as git names it; git refuses `./a` or a full path, and one commit that fails holds up all behind it."""
    root, full = os.path.abspath(repo), os.path.abspath(os.path.join(repo, path))
    if not Path(full).is_relative_to(root) or full == root:
        raise SystemExit(f"not in {repo}: {path}")
    return Path(full).relative_to(root).as_posix()


def refuse_unlinted(plan, full, path):
    """Stop a gate's new registration that doesn't say which lints its design was checked against."""
    if not (full.name.startswith("registration") and full.suffix == ".md"):
        return
    if told(plan["repo"], "ls-files", "--", path) or any((c.get("blobs") or {}).get(path) for c in plan["commits"]):
        return    # registered before; its content is fixed
    if gaps := memlint.registration_gaps(full):
        raise SystemExit(f"{path}: {'; '.join(gaps)}\nadd a \"Lints checked\" part (gate skill, step 2)")


def check_reviewed(repo, blobs):
    """Print the steps with no receipt for this content; with `reviewed_commits` on, refuse code that lacks one."""
    gaps = receipts.missing(repo, {p: b and b[1] for p, b in blobs.items()})
    for p, steps in gaps.items():
        print(f"WARNING no receipt for {', '.join(steps)}: {p}")
    if stackconfig.setting("reviewed_commits", repo) and (code := [p for p in gaps if Path(p).suffix in hooks.CODE_EXT]):
        raise SystemExit(f"not queued: {len(code)} code files have no review on record. Do the steps and record them with receipts.py, "
                         'or record why not: receipts.py short "<why the change is small>" | skip <step> "<owner\'s words>"')


def main(argv):
    if argv == ["run"]:
        run()
    elif argv[:1] == ["add"] and len(argv) >= 4:
        add(*argv[1:])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
