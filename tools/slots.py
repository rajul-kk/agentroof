"""Job slots with a RAM budget, and the line in front of them (behaviour: README.md).

CLI: python slots.py status | acquire <job> <light|medium|heavy> <ram_gb> <expected_min> [pid] | release <id> [rc]
                     | request <job> <light|medium|heavy> <ram_gb> <expected_min> <pid> | wait <ticket> [--timeout-min N]
"""
import ctypes
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import eventlog
import stackconfig
from proc import pid_alive
from stackconfig import CFG
from stalelock import break_stale, write_atomic

ROOT = Path(os.environ.get("SLOTS_DIR", CFG["slots_dir"]))
LIMIT = {"light": 4, "medium": int(os.environ.get("SLOTS_MEDIUM_LIMIT", 2)), "heavy": 1}  # raise only with the owner's per-occasion yes; log it
OS_RESERVE_GB = 4.0
MARGIN_GB = float(os.environ.get("SLOTS_MARGIN_GB", 2.0))  # lower only with the owner's per-occasion yes; log it
# free RAM a medium job needs beside a heavy one; SLOTS_MEDIUM_MIN_FREE_GB lowers it for one call when the user allows
MEDIUM_MIN_FREE_GB = float(os.environ.get("SLOTS_MEDIUM_MIN_FREE_GB", 4.0))
RAMP_MIN = 5  # a job this new may not have allocated its RAM yet, so free RAM still counts it as free
RESOURCE_FLOATS = ("os_reserve_gb", "margin_gb", "medium_min_free_gb")
RESOURCE_CLASSES = ("light", "medium", "heavy")


def validate_resources(res):
    """Validate CFG['resources'] shape and values, raising ValueError with the exact key path."""
    if res is None or res == {}:
        return {}
    if not isinstance(res, dict):
        raise ValueError("resources: expected an object")
    unknown = sorted(set(res) - {*RESOURCE_FLOATS, "limits"})
    if unknown:
        raise ValueError(f"resources: unknown keys {unknown}")
    out = {}
    for k in RESOURCE_FLOATS:
        if k not in res:
            continue
        v = res[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
            raise ValueError(f"resources.{k}: expected a finite non-negative number")
        out[k] = float(v)
    if "limits" in res:
        lim = res["limits"]
        if not isinstance(lim, dict):
            raise ValueError("resources.limits: expected an object")
        bad = sorted(set(lim) - set(RESOURCE_CLASSES))
        if bad:
            raise ValueError(f"resources.limits: unknown classes {bad}")
        out["limits"] = {}
        for k, v in lim.items():
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                raise ValueError(f"resources.limits.{k}: expected a non-negative integer")
            out["limits"][k] = v
    return out


def effective_limits(cfg=None, env=None):
    """Resolve slot limits and RAM knobs with precedence SLOTS_* env > CFG['resources'] > defaults."""
    cfg = CFG if cfg is None else cfg
    env = os.environ if env is None else env
    limits = dict(LIMIT)
    floats = {"os_reserve_gb": float(OS_RESERVE_GB), "margin_gb": float(MARGIN_GB),
              "medium_min_free_gb": float(MEDIUM_MIN_FREE_GB)}
    sources = {k: "default" for k in RESOURCE_FLOATS}
    sources.update({f"limits.{k}": "default" for k in RESOURCE_CLASSES})
    res = validate_resources(cfg.get("resources", {}))
    for k in RESOURCE_FLOATS:
        if k in res:
            floats[k] = res[k]
            sources[k] = "config"
    for k, v in res.get("limits", {}).items():
        limits[k] = v
        sources[f"limits.{k}"] = "config"
    for k, name in (("os_reserve_gb", "SLOTS_OS_RESERVE_GB"), ("margin_gb", "SLOTS_MARGIN_GB"),
                    ("medium_min_free_gb", "SLOTS_MEDIUM_MIN_FREE_GB")):
        if name in env:
            floats[k] = float(env[name])
            sources[k] = "env"
    for k in RESOURCE_CLASSES:
        name = f"SLOTS_{k.upper()}_LIMIT"
        if name in env:
            limits[k] = int(env[name])
            sources[f"limits.{k}"] = "env"
    return {"limits": limits, **floats, "sources": sources}


class _MEM(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def _windows_memory():
    m = _MEM()
    m.dwLength = ctypes.sizeof(_MEM)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m


def commit_gb():
    """(promised, limit) in GB on Windows, where programs crash once RAM plus page file is all promised; None elsewhere."""
    if os.name != "nt":
        return None
    m = _windows_memory()
    return (m.ullTotalPageFile - m.ullAvailPageFile) / 2 ** 30, m.ullTotalPageFile / 2 ** 30


def memory_gb():
    """(total, free) RAM in GB; on Windows free is at most what it can still promise."""
    if sys.platform == "darwin":    # no /proc, and sysconf doesn't count available pages
        page = os.sysconf("SC_PAGE_SIZE")
        out = subprocess.run(["/usr/bin/vm_stat"], capture_output=True, text=True, check=True).stdout
        return os.sysconf("SC_PHYS_PAGES") * page / 2 ** 30, mac_free_pages(out) * page / 2 ** 30
    if os.name != "nt":
        try:
            info = dict(ln.split(":", 1) for ln in Path("/proc/meminfo").read_text().splitlines() if ":" in ln)
            kb = lambda k: int(info[k].split()[0]) / 2 ** 20  # noqa: E731
            return kb("MemTotal"), kb("MemAvailable")
        except (OSError, KeyError, ValueError):  # not Linux: free = free pages only, an underestimate
            page = os.sysconf("SC_PAGE_SIZE")
            return (os.sysconf("SC_PHYS_PAGES") * page / 2 ** 30,
                    os.sysconf("SC_AVPHYS_PAGES") * page / 2 ** 30 if "SC_AVPHYS_PAGES" in os.sysconf_names else 0.0)
    m = _windows_memory()
    return m.ullTotalPhys / 2 ** 30, min(m.ullAvailPhys, m.ullAvailPageFile) / 2 ** 30


def mac_free_pages(vm_stat):
    """Free, speculative and inactive pages: what macOS can hand out without swapping."""
    return sum(int(n) for n in re.findall(r"^Pages (?:free|inactive|speculative):\s+(\d+)", vm_stat, re.M))


def disks(drives=None, usage=shutil.disk_usage):
    """{drive: free GB} for the configured drives; job outputs can fill a drive and block every write."""
    return {d.rstrip("/\\") or "/": round(usage(d).free / 2**30, 1) for d in drives or CFG["disks"]}


class _Mutex:
    """A short critical section across processes: mkdir is atomic. Broken after 30 s (a crashed holder)."""

    def __init__(self, root):
        self.d = root / "slots.mutex"

    def __enter__(self):
        for _ in range(300):
            try:
                self.d.mkdir(parents=True)
                return self
            except FileExistsError:
                if break_stale(self.d, 30):
                    continue
                time.sleep(0.05)
        raise TimeoutError("slots mutex busy for 15 s")

    def __exit__(self, *exc):
        try:
            self.d.rmdir()
        except OSError:
            pass


def holders(root=ROOT, now=None, prune=True):
    """Live holders; stale ones are deleted, or with prune=False kept and marked `stale`."""
    now = now or datetime.now()
    out = []
    for f in (root / "slots").glob("*.json"):
        try:
            h = json.loads(f.read_text(encoding="utf-8"))
            too_old = now - datetime.fromisoformat(h["start"]) > timedelta(minutes=2 * float(h["expected_min"]))
            h["cls"], h["id"], h["ram_gb"]  # the fields status and decide read: missing ones skip the file
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"slots: skipping unreadable holder {f.name}: {type(exc).__name__}: {exc}", file=sys.stderr)
            continue
        alive = pid_alive(h.get("pid"))
        if alive is False or (too_old and not h.get("pid")):
            if not prune:
                out.append({**h, "stale": "process gone" if alive is False else "overdue"})
                continue
            try:
                f.unlink()
            except FileNotFoundError:
                continue
            if h["cls"] == "heavy":
                _drop_heavy_dir(root, h["id"])
            if alive is None:
                _record_timing(h, now)    # overruns matter most to the estimates and never reach release
            continue
        out.append({**h, "overdue": True} if too_old else h)
    return out


def holder_label(h):
    return f" ({h['stale']})" if h.get("stale") else " (overdue, reserved)" if h.get("overdue") else ""


def _drop_heavy_dir(root, sid):
    d = root / "heavy"
    try:
        if f"slot: {sid}" in (d / "owner.txt").read_text(encoding="utf-8"):
            (d / "owner.txt").unlink()
            d.rmdir()
    except OSError:
        pass


def decide(cls, ram_gb, live, total_gb, free_gb, heavy_dir_held, eff=None):
    """Pure rule: (ok, reason). Kept separate so it can be tested without files or the OS."""
    eff = effective_limits() if eff is None else eff
    limits = eff["limits"]
    if cls not in limits:
        return False, f"unknown class {cls}"
    if sum(h["cls"] == cls for h in live) >= limits[cls]:
        return False, f"all {limits[cls]} {cls} slots taken"
    if cls == "heavy" and heavy_dir_held:
        return False, f"{ROOT / 'heavy'} is held (older convention)"
    reserved = sum(h["ram_gb"] for h in live)
    if reserved + ram_gb > total_gb - eff["os_reserve_gb"]:
        return False, f"RAM budget: {reserved:.1f} GB reserved + {ram_gb} > {total_gb - eff['os_reserve_gb']:.1f}"
    if free_gb < ram_gb + eff["margin_gb"]:
        return False, f"free RAM {free_gb:.1f} GB < {ram_gb} + {eff['margin_gb']}"
    if cls == "medium" and (heavy_dir_held or any(h["cls"] == "heavy" for h in live)) and free_gb < eff["medium_min_free_gb"]:
        return False, f"a heavy job runs and free RAM {free_gb:.1f} GB < {eff['medium_min_free_gb']}"
    return True, "ok"


def acquire(job, cls, ram_gb, expected_min, pid=None, root=ROOT, mem=memory_gb, from_queue=False, sid=None):
    """Slot id (sid if given), or None and the reason; a caller with a pid takes its turn in the queue."""
    if not from_queue:
        if pid:
            return join(job, cls, ram_gb, expected_min, pid, root, mem)
        tick(root, mem)
        if n := len(waiting(root)):
            return None, f"{n} job(s) queued first: pass a pid to take a turn"
    with _Mutex(root):
        live = holders(root)
        heavy = root / "heavy"
        total, free = mem()
        now = datetime.now()
        free -= sum(h["ram_gb"] for h in live
                    if now - datetime.fromisoformat(h["start"]) < timedelta(minutes=RAMP_MIN))
        ok, why = decide(cls, float(ram_gb), live, total, free, heavy.exists())
        if not ok:
            return None, why
        sid = sid or uuid.uuid4().hex[:8]
        h = dict(id=sid, job=job, cls=cls, ram_gb=float(ram_gb), expected_min=float(expected_min), pid=pid,
                 start=datetime.now().isoformat(timespec="seconds"))
        (root / "slots").mkdir(parents=True, exist_ok=True)
        tmp = root / "slots" / f"{sid}.tmp"     # not *.json, so holders() never reads half a record
        tmp.write_text(json.dumps(h), encoding="utf-8")
        os.replace(tmp, root / "slots" / f"{sid}.json")
        if cls == "heavy":
            heavy.mkdir()
            write_owner(root, h)
        return sid, "ok"


def write_owner(root, h):
    """The heavy lock's owner record, which release checks before removing the lock."""
    tmp = root / "heavy" / "owner.tmp"
    tmp.write_text(f"job: {h['job']}\nslot: {h['id']}\npid: {h['pid']}\nstart: {h['start']}\n"
                   f"expected_minutes: {h['expected_min']}\n", encoding="utf-8")
    os.replace(tmp, root / "heavy" / "owner.txt")


def release(sid, root=ROOT, rc=None):
    with _Mutex(root):
        f = root / "slots" / f"{sid}.json"
        try:
            h = json.loads(f.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return False
        f.unlink()
        if h["cls"] == "heavy":
            _drop_heavy_dir(root, sid)
    if rc in (None, "0"):    # a crashed or cancelled run would read as a fast one
        _record_timing(h, datetime.now())
    return True


def _record_timing(h, now):
    try:
        import learn
        learn.timing(h["job"], h["cls"], h["expected_min"], (now - datetime.fromisoformat(h["start"])).total_seconds() / 60)
    except (OSError, KeyError, ValueError) as exc:
        print(f"slots: timing not recorded: {exc}", file=sys.stderr)


# ---- the line in front of the slots: who goes next, and who may pass ----
def _queue(root):
    return root / "queue"


HEAD_START_MIN = {"high": 60, "normal": 0, "low": -60}


def turn(t):
    """A ticket's place in line, lowest first. `mixed` adds a job's length to its arrival, so a short one passes a long one
    but only for as long as the long one would run; priority is an hour's head start."""
    order, came = stackconfig.setting("queue_order"), t["t"] / 6e10
    at = {"arrival": came, "shortest": t["expected_min"]}.get(order, came + t["expected_min"])
    return at - HEAD_START_MIN.get(t.get("priority"), 0), t["t"], t["id"]


def _tickets(root):
    out = []
    for f in _queue(root).glob("*.json"):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(out, key=turn)


def _write(root, t):
    _queue(root).mkdir(parents=True, exist_ok=True)
    write_atomic(_queue(root) / f"{t['id']}.json", json.dumps(t))


def request(job, cls, ram_gb, expected_min, pid, root=ROOT, mem=memory_gb, tid=None, priority=None):
    """Ticket id, or None and why when the job could never get a slot."""
    eff = effective_limits()
    if cls not in eff["limits"]:
        return None, f"unknown class {cls}"
    if eff["limits"][cls] <= 0:
        return None, f"all 0 {cls} slots taken"
    if float(ram_gb) > mem()[0] - eff["os_reserve_gb"]:
        return None, f"{ram_gb} GB is more than this machine can ever reserve"
    t = {"id": tid or uuid.uuid4().hex[:8], "job": job, "cls": cls, "ram_gb": float(ram_gb),
         "expected_min": float(expected_min), "pid": int(pid), "priority": priority or stackconfig.setting("priority")}
    with _Mutex(_queue(root)):
        # Windows clocks tick in milliseconds, so back-to-back requests could tie and fall to the random id
        t["t"] = max(time.time_ns(), max((x["t"] for x in _tickets(root)), default=0) + 1)
        _write(root, t)
    return t["id"], "queued"


def tick(root=ROOT, mem=memory_gb):
    """Grant slots in turn; a job short of RAM holds back every later one, a full class only its own."""
    granted, full = [], set()
    with _Mutex(_queue(root)):
        with _Mutex(root):    # clear dead holders, then adopt grants a dead tick made but never recorded
            live = {h["id"]: h for h in holders(root)}
        for t in _tickets(root):
            h = live.get(t["id"])
            if not t.get("sid") and h and (h["job"], h["pid"]) == (t["job"], t["pid"]):
                owner = root / "heavy" / "owner.txt"
                if h["cls"] == "heavy" and f"slot: {h['id']}" not in (owner.read_text(encoding="utf-8")
                                                                     if owner.exists() else ""):  # died before it
                    with _Mutex(root):
                        (root / "heavy").mkdir(exist_ok=True)
                        write_owner(root, h)
                _write(root, dict(t, sid=t["id"]))
                eventlog.emit(t["job"], "granted", slot=t["id"], ticket=t["id"], adopted=True)
                granted.append((t["id"], t["id"]))
        for t in _tickets(root):
            if pid_alive(t["pid"]) is False:
                (_queue(root) / f"{t['id']}.json").unlink(missing_ok=True)
                continue
            if t.get("sid") or t["cls"] in full:
                continue
            sid = acquire(t["job"], t["cls"], t["ram_gb"], t["expected_min"], t["pid"], root=root, mem=mem,
                                from_queue=True, sid=t["id"])[0]
            if sid:
                try:
                    _write(root, dict(t, sid=sid))
                except OSError:
                    release(sid, root=root, rc="1")
                    raise
                eventlog.emit(t["job"], "granted", slot=sid, ticket=t["id"])
                granted.append((t["id"], sid))
                continue
            live = holders(root, prune=False)    # deleting dead holders needs the slot mutex
            if sum(h["cls"] == t["cls"] for h in live) < effective_limits()["limits"][t["cls"]] and not (
                    t["cls"] == "heavy" and (root / "heavy").exists()):
                granted += _backfill(root, mem, t, full)
                break
            full.add(t["cls"])  # an earlier ticket of this class waits, so a slot freed mid-pass stays its
    return granted


BACKFILL_STOP_MIN = 60    # starvation guard: once the head has waited this long, nothing passes it


def _ends(h):
    return datetime.fromisoformat(h["start"]) + timedelta(minutes=float(h["expected_min"]))


def fits_at(t, root, mem):
    """When the ticket would fit if slot holders end on time; None when RAM outside the slots holds it back."""
    live = sorted(holders(root, prune=False), key=_ends)
    total, free = mem()
    for i, h in enumerate(live):
        free += h["ram_gb"]
        if decide(t["cls"], t["ram_gb"], live[i + 1:], total, free, False)[0]:
            return max(datetime.now(), _ends(h))
    return None


def _backfill(root, mem, head, full):
    """Grant later tickets that end before the RAM-starved head could start (EASY backfill). While programs outside the
    queue hold what the head needs, holding others back frees nothing for it, so whatever fits may run."""
    shadow, waited = fits_at(head, root, mem), (time.time_ns() - head["t"]) / 6e10
    if shadow and waited > max(BACKFILL_STOP_MIN, head["expected_min"] if stackconfig.setting("queue_order") == "mixed" else 0):
        return []
    granted, line = [], _tickets(root)
    for t in line[[x["id"] for x in line].index(head["id"]) + 1:]:
        if (t.get("sid") or t["cls"] in full or pid_alive(t["pid"]) is False
                or shadow and datetime.now() + timedelta(minutes=t["expected_min"]) > shadow):
            continue
        sid = acquire(t["job"], t["cls"], t["ram_gb"], t["expected_min"], t["pid"], root=root, mem=mem,
                            from_queue=True, sid=t["id"])[0]
        if sid:
            try:
                _write(root, dict(t, sid=sid))
            except OSError:
                release(sid, root=root, rc="1")
                raise
            eventlog.emit(t["job"], "granted", slot=sid, ticket=t["id"], backfill=head["id"])
            granted.append((t["id"], sid))
    return granted


def wait(ticket, timeout_min=60, poll_s=30, root=ROOT, mem=memory_gb, withdraw=True):
    """Slot id once granted; None after the timeout, withdrawing the ticket unless withdraw=False keeps its place."""
    f = _queue(root) / f"{ticket}.json"
    end = time.monotonic() + timeout_min * 60
    while True:
        try:
            tick(root, mem)
            last = time.monotonic() >= end
            with _Mutex(_queue(root)):
                try:
                    sid = json.loads(f.read_text(encoding="utf-8")).get("sid")
                except (OSError, ValueError):
                    return None
                if sid or (last and withdraw):
                    f.unlink()
                    return sid
                if last:
                    return None
        except TimeoutError:  # a waiter killed mid-tick leaves the lock until it goes stale; withdraw after that
            pass
        time.sleep(poll_s)


def withdraw(ticket, root=ROOT):
    """Take a ticket that has no slot yet out of the line; its waiter then gets None."""
    with _Mutex(_queue(root)):
        if any(t["id"] == ticket and not t.get("sid") for t in _tickets(root)):
            (_queue(root) / f"{ticket}.json").unlink(missing_ok=True)


def join(job, cls, ram_gb, expected_min, pid, root=ROOT, mem=memory_gb):
    """For a caller polling acquire: files its ticket on the first call, returns its slot once granted."""
    with _Mutex(_queue(root)):  # a ticket read mid-rewrite would look missing and be filed twice
        mine = next((t for t in _tickets(root) if t["pid"] == int(pid) and t["job"] == job), None)
    tid, why = (mine["id"], "") if mine else request(job, cls, ram_gb, expected_min, pid, root, mem)
    if not tid:
        return None, why
    tick(root, mem)
    f = _queue(root) / f"{tid}.json"
    with _Mutex(_queue(root)):
        try:
            sid = json.loads(f.read_text(encoding="utf-8")).get("sid")
        except (OSError, ValueError):
            return None, "ticket gone"
        if sid:
            f.unlink()
            return sid, "ok"
        ahead = [t["id"] for t in waiting(root)]
    return None, f"queued: {ahead.index(tid) + 1} of {len(ahead)}"


def waiting(root=ROOT):
    """Tickets still in line; one whose launcher died is left out (the next tick deletes it)."""
    return [t for t in _tickets(root) if not t.get("sid") and pid_alive(t["pid"]) is not False]


def main(argv):
    cmd = argv[0] if argv else "status"
    if cmd == "status":
        total, free = memory_gb()
        eff = effective_limits()
        lim = eff["limits"]
        env_keys = [k for k, src in eff["sources"].items() if src == "env"]
        note = f"; env overrides config: {', '.join(env_keys)}" if env_keys else ""
        print(f"RAM {free:.1f} of {total:.1f} GB free; heavy dir {'held' if (ROOT / 'heavy').exists() else 'free'}; "
              f"limits light={lim['light']} medium={lim['medium']} heavy={lim['heavy']}, "
              f"reserve={eff['os_reserve_gb']:g} GB, margin={eff['margin_gb']:g} GB, "
              f"medium_min_free={eff['medium_min_free_gb']:g} GB{note}")
        for h in holders(prune=False):
            print(f"  {h['id']} {h['cls']:6s} {h['ram_gb']:4.1f} GB  {h['job']}  since {h['start']}{holder_label(h)}")
        line = waiting()
        for n, t in enumerate(line, 1):
            print(f"  {n}. {t['id']} {t['cls']:6s} {t['ram_gb']:4.1f} GB  {t['job']}")
        print(f"{len(line)} waiting")
    elif cmd == "acquire":
        sid, why = acquire(argv[1], argv[2], float(argv[3]), float(argv[4]), int(argv[5]) if len(argv) > 5 else None)
        print(sid or f"refused: {why}")
        sys.exit(0 if sid else 1)
    elif cmd == "release":
        sys.exit(0 if release(argv[1], rc=argv[2] if len(argv) > 2 else None) else 1)
    elif cmd == "request" and len(argv) == 6:
        tid, why = request(argv[1], argv[2], float(argv[3]), float(argv[4]), int(argv[5]))
        print(tid or f"refused: {why}")
        sys.exit(0 if tid else 1)
    elif cmd == "wait" and len(argv) in (2, 4):
        mins = float(argv[3]) if len(argv) == 4 and argv[2] == "--timeout-min" else 60
        sid = wait(argv[1], mins)
        print(sid or f"no slot within {mins:g} min")
        sys.exit(0 if sid else 1)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
