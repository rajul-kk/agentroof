"""Run every test of the stack, a few parts side by side, on settings of their own: no test sees this machine's log, queue or slots.

CLI: python selftest.py [jobs=3]    the test command for `safemerge --land <branch> python tools/selftest.py`
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARDS = 4    # the main tests take most of the time, so they are dealt out


def parts():
    """[(folder, shard)]: the main tests in shards, then each add-on's."""
    addons = sorted({p.parent for kind in ("extensions", "modules") for p in (ROOT / kind).glob("*/tools/test_*.py")})
    return [(ROOT / "tools", f"{i}/{SHARDS}") for i in range(SHARDS)] + [(d, "0/1") for d in addons]


def run(part):
    folder, shard = part
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="selftest-", ignore_cleanup_errors=True) as tmp:
        cfg = Path(tmp, "config.json")
        cfg.write_text(json.dumps({k: str(Path(tmp, k)) for k in (
            "memory_dir", "events_log", "learn_log", "slots_dir", "commit_schedule", "push_schedule")}), encoding="utf-8")
        env = {**os.environ, "DEVSTACK_CONFIG": str(cfg), "EVENTLOG": str(Path(tmp, "events_log")), "SLOTS_DIR": str(Path(tmp, "slots_dir")),
               "COMMIT_SCHEDULE": str(Path(tmp, "commit_schedule")), "TEST_SHARD": shard, "PYTHONDONTWRITEBYTECODE": "1"}
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short", str(folder)],
                           cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    last = (r.stdout.strip().splitlines() or [r.stderr])[-1]
    print(f"{'FAILED' if r.returncode else 'ok'}: {folder.relative_to(ROOT).as_posix()} {shard}, {time.monotonic() - start:.0f} s: {last}", flush=True)
    if r.returncode:
        print(r.stdout + r.stderr, flush=True)
    return r.returncode


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    with ThreadPoolExecutor(int(argv[0]) if argv else 3) as pool:
        return int(any(list(pool.map(run, parts()))))


if __name__ == "__main__":
    sys.exit(main())
