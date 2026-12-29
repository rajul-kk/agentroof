"""Shared files: OS file locks, atomic writes, and breaking a lock left by a crashed holder but not a live one."""
import os
import time
from pathlib import Path


def break_stale(lock, max_age_s):
    """True when `lock` was older than max_age_s and is now gone (the caller retries taking it)."""
    lock = Path(lock)
    try:
        old = lock.stat().st_mtime
    except FileNotFoundError:
        return True
    if time.time() - old <= max_age_s:
        return False
    grab = lock.with_name(f"{lock.name}.{os.getpid()}.{time.monotonic_ns()}.stale")
    try:
        os.rename(lock, grab)
    except OSError:
        return True                    # another waiter moved it first: retry the take
    if grab.stat().st_mtime != old:    # a live holder's fresh lock, taken after our stat: give it back
        try:
            os.rename(grab, lock)
        except OSError:
            pass  # shortcut: a third process took the lock meanwhile; two holders possible, only after a crash
        return False
    (grab.rmdir if grab.is_dir() else grab.unlink)()
    return True


def try_lock(path):
    """Open and exclusively lock `path`; the handle (kept by the caller) holds the lock. None if another holds it."""
    fh = open(path, "a+")  # noqa: SIM115
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    return fh


def lock_held(path):
    """True if another process holds an exclusive lock on `path` (taken and dropped at once if free)."""
    if not Path(path).exists():
        return False
    fh = try_lock(path)
    if fh is None:
        return True
    fh.close()
    return False


class FileLock:
    """Exclusive OS lock on a file beside `path`, held across load-change-save; the OS drops it when the holder exits,
    so a slow live holder keeps it and a dead one never blocks."""

    def __init__(self, path, wait_s=10.0):
        self.lock, self.wait_s = Path(f"{path}.lock"), wait_s

    def __enter__(self):
        end = time.monotonic() + self.wait_s
        while True:
            try:
                self.fh = try_lock(self.lock)
            except PermissionError:
                # Windows denies opening a file that age-based code is deleting or a scanner holds: wait it out
                if os.name != "nt" or time.monotonic() > end:
                    raise
                self.fh = None
            if self.fh:
                return self
            if time.monotonic() > end:
                raise SystemExit(f"{self.lock} is held; try again")
            time.sleep(0.1)

    def __exit__(self, *_):
        self.fh.close()


def write_atomic(path, text):
    """Write beside the file, then replace it, so a reader never sees half a file."""
    tmp = Path(f"{path}.tmp")
    tmp.write_bytes(text) if isinstance(text, bytes) else tmp.write_text(text, encoding="utf-8")
    end = time.monotonic() + 5
    while True:
        try:
            return os.replace(tmp, path)
        except PermissionError:    # Windows refuses while a reader has the file open
            if os.name != "nt" or time.monotonic() > end:
                raise
            time.sleep(0.02)


def append_line(path, line, rotate_bytes=None, wait_s=10.0):
    """Add one line to a shared log, first moving a log over `rotate_bytes` to `<name>.1<ext>`."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    def write():
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    try:
        with FileLock(f"{path}.append", wait_s):    # Windows appends by seek then write: two at once overwrite each other
            try:
                if rotate_bytes and path.stat().st_size > rotate_bytes:
                    os.replace(path, path.with_name(f"{path.stem}.1{path.suffix}"))
            except OSError:    # no log yet, or another process has it open: a later line rotates it
                pass
            write()
    except SystemExit:    # held too long: a line that might be overwritten beats one never written
        write()
